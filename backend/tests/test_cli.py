import sqlite3
import threading
import time

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import sessionmaker

from app import cli
from app.audit import service as audit_service
from app.auth import service as auth_service
from app.auth.passwords import verify_password
from app.db.models import AuditLogORM
from app.db.session import Base, make_engine
from app.db.snapshot import create_snapshot

EMAIL = "ann@lab.example"


@pytest.fixture()
def cli_db(tmp_path, monkeypatch):
    engine = make_engine(f"sqlite:///{tmp_path / 'cli.db'}")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    monkeypatch.setattr(cli, "SessionLocal", session_factory)
    yield session_factory
    engine.dispose()


def _printed_password(output: str) -> str:
    return output.strip().splitlines()[-1].split(": ", 1)[1]


def _audit(session_factory) -> list[tuple[str, str, str | None]]:
    with session_factory() as db:
        rows = db.scalars(select(AuditLogORM).order_by(AuditLogORM.seq))
        return [(row.action, row.actor_email, row.target_id) for row in rows]


def test_create_user_prints_a_one_time_password_and_audits_it(cli_db, capsys):
    assert cli.main(["create-user", "--email", "Ann@Lab.example", "--role", "admin"]) == 0

    password = _printed_password(capsys.readouterr().out)
    with cli_db() as db:
        user = auth_service.find_user(db, EMAIL)
        assert user.role == "admin" and user.must_change_password
        assert verify_password(user.password_hash, password)
    assert _audit(cli_db) == [("user.create", "cli", EMAIL)]


def test_create_user_refuses_an_existing_email(cli_db, capsys):
    cli.main(["create-user", "--email", EMAIL, "--role", "reviewer"])

    assert cli.main(["create-user", "--email", EMAIL, "--role", "admin"]) == 1
    assert "already exists" in capsys.readouterr().err


def test_commands_on_an_unknown_user_fail(cli_db, capsys):
    assert cli.main(["disable-user", "--email", "nobody@lab.example"]) == 1
    assert "No user" in capsys.readouterr().err


def test_disable_user_ends_the_users_sessions(cli_db):
    cli.main(["create-user", "--email", EMAIL, "--role", "reviewer"])
    with cli_db() as db:
        token = auth_service.issue_session(db, auth_service.find_user(db, EMAIL), mfa_verified=True)
        db.commit()

    assert cli.main(["disable-user", "--email", EMAIL]) == 0

    with cli_db() as db:
        assert auth_service.resolve_session(db, token) is None
    assert _audit(cli_db)[-1] == ("user.disable", "cli", EMAIL)


def test_reset_password_prints_a_new_one_time_password(cli_db, capsys):
    cli.main(["create-user", "--email", EMAIL, "--role", "reviewer"])
    capsys.readouterr()

    assert cli.main(["reset-password", "--email", EMAIL]) == 0

    password = _printed_password(capsys.readouterr().out)
    with cli_db() as db:
        assert auth_service.login(db, EMAIL, password).token is not None
    assert _audit(cli_db)[-1] == ("user.reset_password", "cli", EMAIL)


def test_reset_mfa_clears_totp(cli_db):
    cli.main(["create-user", "--email", EMAIL, "--role", "reviewer"])
    with cli_db() as db:
        user = auth_service.find_user(db, EMAIL)
        auth_service.begin_enrollment(user)
        user.totp_enabled = True
        db.commit()

    assert cli.main(["reset-mfa", "--email", EMAIL]) == 0

    with cli_db() as db:
        assert not auth_service.find_user(db, EMAIL).totp_enabled
    assert _audit(cli_db)[-1] == ("user.reset_mfa", "cli", EMAIL)


def test_issue_token_refuses_a_user_who_still_has_a_one_time_password(cli_db, capsys):
    cli.main(["create-user", "--email", EMAIL, "--role", "admin"])

    assert cli.main(["issue-token", "--email", EMAIL]) == 1
    assert "one-time password" in capsys.readouterr().err


def test_issue_token_prints_a_verified_session_token(cli_db, capsys):
    cli.main(["create-user", "--email", EMAIL, "--role", "admin"])
    with cli_db() as db:
        auth_service.find_user(db, EMAIL).must_change_password = False
        db.commit()
    capsys.readouterr()

    assert cli.main(["issue-token", "--email", EMAIL]) == 0

    token = capsys.readouterr().out.strip()
    with cli_db() as db:
        session, _ = auth_service.resolve_session(db, token)
        assert session.mfa_verified
    assert _audit(cli_db)[-1] == ("user.issue_token", "cli", EMAIL)


def test_verify_audit_reports_an_intact_log(cli_db, capsys):
    cli.main(["create-user", "--email", EMAIL, "--role", "admin"])
    capsys.readouterr()

    assert cli.main(["verify-audit"]) == 0
    assert "intact: 1 entries" in capsys.readouterr().out


def test_verify_audit_fails_on_a_changed_entry(cli_db, capsys):
    cli.main(["create-user", "--email", EMAIL, "--role", "admin"])
    with cli_db() as db:
        db.execute(text("UPDATE audit_log SET actor_email = 'someone-else' WHERE seq = 1"))
        db.commit()

    assert cli.main(["verify-audit"]) == 2
    assert "seq 1" in capsys.readouterr().out


def test_snapshot_copies_every_row_and_reports_an_intact_chain(cli_db, tmp_path, capsys):
    cli.main(["create-user", "--email", EMAIL, "--role", "admin"])
    cli.main(["create-user", "--email", "rev@lab.example", "--role", "reviewer"])
    capsys.readouterr()
    target = tmp_path / "copy.db"

    assert cli.main(["snapshot", "--to", str(target)]) == 0

    assert "intact: 2 entries" in capsys.readouterr().out
    copy = sessionmaker(bind=make_engine(f"sqlite:///{target}"))()
    assert [row.action for row in copy.scalars(select(AuditLogORM).order_by(AuditLogORM.seq))] == [
        "user.create",
        "user.create",
    ]
    assert auth_service.find_user(copy, "rev@lab.example") is not None
    copy.close()


def test_snapshot_refuses_to_overwrite_a_file(cli_db, tmp_path, capsys):
    target = tmp_path / "copy.db"
    target.write_text("keep me")

    assert cli.main(["snapshot", "--to", str(target)]) == 1

    assert target.read_text() == "keep me"
    assert "already exists" in capsys.readouterr().err


def test_snapshot_of_a_tampered_log_reports_the_broken_chain(cli_db, tmp_path, capsys):
    cli.main(["create-user", "--email", EMAIL, "--role", "admin"])
    with cli_db() as db:
        db.execute(text("UPDATE audit_log SET actor_email = 'someone-else' WHERE seq = 1"))
        db.commit()
    capsys.readouterr()

    assert cli.main(["snapshot", "--to", str(tmp_path / "copy.db")]) == 2
    assert "BROKEN at seq 1" in capsys.readouterr().out


def test_a_snapshot_taken_during_writes_has_an_intact_chain(cli_db, tmp_path):
    stop = threading.Event()

    def keep_writing() -> None:
        index = 0
        while not stop.is_set():
            with cli_db() as db:
                audit_service.record(db, audit_service.CLI_ACTOR, "test.write", details={"index": index})
                db.commit()
            index += 1

    writer = threading.Thread(target=keep_writing)
    writer.start()
    try:
        time.sleep(0.2)
        with cli_db() as db:
            create_snapshot(db.get_bind(), tmp_path / "copy.db")
    finally:
        stop.set()
        writer.join()

    copy = sessionmaker(bind=make_engine(f"sqlite:///{tmp_path / 'copy.db'}"))()
    report = audit_service.verify_chain(copy)
    copy.close()
    assert report.problem is None
    assert report.checked > 0


def test_snapshot_never_creates_a_missing_database(tmp_path, monkeypatch):
    missing = tmp_path / "not-there-yet.db"
    monkeypatch.setattr(cli, "SessionLocal", sessionmaker(bind=make_engine(f"sqlite:///{missing}")))

    with pytest.raises(sqlite3.OperationalError):
        cli.main(["snapshot", "--to", str(tmp_path / "copy.db")])

    assert not missing.exists()
