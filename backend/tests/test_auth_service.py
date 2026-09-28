import pytest

from app.auth import service as auth_service
from app.auth.passwords import verify_password
from app.auth.roles import Role, has_role
from app.auth.totp import decrypt_secret
from tests.auth_helpers import code_at

EMAIL = "ann@lab.example"


def _user(db, role: Role = Role.REVIEWER):
    user, one_time_password = auth_service.create_user(db, "  Ann@Lab.example ", role)
    db.commit()
    return user, one_time_password


def _enrolled_user(db, clock):
    user, one_time_password = _user(db)
    token = auth_service.login(db, EMAIL, one_time_password).token
    session, _ = auth_service.resolve_session(db, token)
    _, secret = auth_service.begin_enrollment(user)
    assert auth_service.verify_second_factor(session, user, code_at(secret, clock.now)).ok
    db.commit()
    return user, one_time_password, secret


def test_admin_has_every_reviewer_right_but_not_the_reverse():
    assert has_role("admin", Role.REVIEWER)
    assert has_role("admin", Role.ADMIN)
    assert has_role("reviewer", Role.REVIEWER)
    assert not has_role("reviewer", Role.ADMIN)


def test_a_new_user_has_a_normalized_email_and_must_change_the_one_time_password(db_session):
    user, one_time_password = _user(db_session)

    assert user.email == EMAIL
    assert user.must_change_password
    assert not user.totp_enabled
    assert len(one_time_password) >= 12
    assert verify_password(user.password_hash, one_time_password)
    assert one_time_password not in user.password_hash


def test_login_fails_the_same_way_for_an_unknown_email_and_a_wrong_password(db_session):
    _user(db_session)

    unknown = auth_service.login(db_session, "nobody@lab.example", "whatever-password")
    wrong = auth_service.login(db_session, EMAIL, "wrong-password")

    assert unknown.token is None and unknown.failure == "unknown_email"
    assert wrong.token is None and wrong.failure == "bad_password"


def test_login_returns_a_session_that_still_needs_the_second_factor(db_session):
    _, one_time_password = _user(db_session)

    result = auth_service.login(db_session, EMAIL, one_time_password)
    session, _ = auth_service.resolve_session(db_session, result.token)

    assert not session.mfa_verified
    assert session.token_hash != result.token


def test_five_wrong_passwords_lock_the_account_for_fifteen_minutes(db_session, clock):
    _, one_time_password = _user(db_session)
    results = [auth_service.login(db_session, EMAIL, "wrong-password") for _ in range(5)]

    assert [result.locked_now for result in results] == [False, False, False, False, True]
    assert auth_service.login(db_session, EMAIL, one_time_password).failure == "locked"

    clock.advance(minutes=15)
    assert auth_service.login(db_session, EMAIL, one_time_password).token is not None


def test_a_disabled_user_cannot_log_in_and_loses_open_sessions(db_session):
    user, one_time_password = _user(db_session)
    token = auth_service.login(db_session, EMAIL, one_time_password).token

    auth_service.disable_user(db_session, user)

    assert auth_service.login(db_session, EMAIL, one_time_password).failure == "disabled"
    assert auth_service.resolve_session(db_session, token) is None


def test_enrollment_keeps_the_same_secret_until_confirmed_and_stores_it_encrypted(db_session):
    user, _ = _user(db_session)

    first_uri, first_secret = auth_service.begin_enrollment(user)
    second_uri, second_secret = auth_service.begin_enrollment(user)

    assert first_secret == second_secret and first_uri == second_uri
    assert first_secret not in user.totp_secret_encrypted
    assert decrypt_secret(user.totp_secret_encrypted) == first_secret


def test_the_first_valid_code_enables_totp_and_verifies_the_session(db_session, clock):
    user, one_time_password = _user(db_session)
    token = auth_service.login(db_session, EMAIL, one_time_password).token
    session, _ = auth_service.resolve_session(db_session, token)
    _, secret = auth_service.begin_enrollment(user)

    result = auth_service.verify_second_factor(session, user, code_at(secret, clock.now))

    assert result.ok
    assert user.totp_enabled and session.mfa_verified


def test_a_code_cannot_be_used_twice(db_session, clock):
    user, one_time_password, secret = _enrolled_user(db_session, clock)
    token = auth_service.login(db_session, EMAIL, one_time_password).token
    session, _ = auth_service.resolve_session(db_session, token)

    result = auth_service.verify_second_factor(session, user, code_at(secret, clock.now))

    assert not result.ok and result.failure == "bad_code"


def test_a_code_from_the_next_time_step_is_accepted_once_the_clock_moves(db_session, clock):
    user, one_time_password, secret = _enrolled_user(db_session, clock)
    clock.advance(seconds=30)
    token = auth_service.login(db_session, EMAIL, one_time_password).token
    session, _ = auth_service.resolve_session(db_session, token)

    assert auth_service.verify_second_factor(session, user, code_at(secret, clock.now)).ok


def test_five_wrong_codes_lock_the_account(db_session, clock):
    user, one_time_password, secret = _enrolled_user(db_session, clock)
    clock.advance(seconds=30)
    token = auth_service.login(db_session, EMAIL, one_time_password).token
    session, _ = auth_service.resolve_session(db_session, token)

    results = [auth_service.verify_second_factor(session, user, "000000") for _ in range(5)]

    assert results[-1].locked_now
    assert auth_service.verify_second_factor(session, user, code_at(secret, clock.now)).failure == "locked"


@pytest.mark.parametrize(
    ("minutes_idle", "still_valid"),
    [(29, True), (30, False)],
)
def test_a_session_expires_after_thirty_idle_minutes(db_session, clock, minutes_idle, still_valid):
    _, one_time_password = _user(db_session)
    token = auth_service.login(db_session, EMAIL, one_time_password).token

    clock.advance(minutes=minutes_idle)

    assert (auth_service.resolve_session(db_session, token) is not None) == still_valid


def test_a_session_expires_twelve_hours_after_login_even_when_active(db_session, clock):
    _, one_time_password = _user(db_session)
    token = auth_service.login(db_session, EMAIL, one_time_password).token

    for _ in range(35):
        clock.advance(minutes=20)
        assert auth_service.resolve_session(db_session, token) is not None
    clock.advance(minutes=20)

    assert auth_service.resolve_session(db_session, token) is None


def test_changing_the_password_revokes_every_other_session(db_session):
    user, one_time_password = _user(db_session)
    kept_token = auth_service.login(db_session, EMAIL, one_time_password).token
    other_token = auth_service.login(db_session, EMAIL, one_time_password).token
    kept_session, _ = auth_service.resolve_session(db_session, kept_token)

    problem = auth_service.change_password(db_session, kept_session, user, one_time_password, "a-much-longer-password")

    assert problem is None
    assert not user.must_change_password
    assert auth_service.resolve_session(db_session, kept_token) is not None
    assert auth_service.resolve_session(db_session, other_token) is None


@pytest.mark.parametrize(
    ("current", "new", "problem"),
    [
        ("wrong-current-password", "a-much-longer-password", "wrong_current_password"),
        (None, "short", "too_short"),
        (None, None, "unchanged"),
    ],
)
def test_a_password_change_is_refused_for_a_reason(db_session, current, new, problem):
    user, one_time_password = _user(db_session)
    token = auth_service.login(db_session, EMAIL, one_time_password).token
    session, _ = auth_service.resolve_session(db_session, token)

    result = auth_service.change_password(
        db_session, session, user, current or one_time_password, new or one_time_password
    )

    assert result == problem
    assert user.must_change_password


def test_reset_password_returns_a_new_one_time_password_and_revokes_sessions(db_session):
    user, one_time_password = _user(db_session)
    token = auth_service.login(db_session, EMAIL, one_time_password).token

    new_password = auth_service.reset_password(db_session, user)

    assert auth_service.resolve_session(db_session, token) is None
    assert user.must_change_password
    assert auth_service.login(db_session, EMAIL, new_password).token is not None


def test_reset_mfa_clears_the_secret_and_revokes_sessions(db_session, clock):
    user, one_time_password, _ = _enrolled_user(db_session, clock)
    token = auth_service.login(db_session, EMAIL, one_time_password).token

    auth_service.reset_mfa(db_session, user)

    assert not user.totp_enabled and user.totp_secret_encrypted is None
    assert auth_service.resolve_session(db_session, token) is None
