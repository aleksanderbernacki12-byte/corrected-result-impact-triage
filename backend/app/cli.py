"""Operator commands. They need shell access to the server, and every change
they make to a user is written to the audit log with the actor "cli".

    python -m app.cli create-user --email ann@lab.example --role admin
    python -m app.cli verify-audit
    python -m app.cli snapshot --to /backups/triage.db
"""

import argparse
import sys
from collections.abc import Callable
from pathlib import Path

from sqlalchemy.orm import Session, sessionmaker

from app.audit import service as audit
from app.audit.service import CLI_ACTOR
from app.auth import service as auth_service
from app.auth.roles import Role
from app.db.models import UserORM
from app.db.session import SessionLocal, make_engine
from app.db.snapshot import create_snapshot


def _existing_user(db: Session, email: str) -> UserORM | None:
    user = auth_service.find_user(db, email)
    if user is None:
        print(f"No user with email {auth_service.normalize_email(email)}.", file=sys.stderr)
    return user


def _audit_user_change(db: Session, action: str, user: UserORM, details: dict | None = None) -> None:
    audit.record(db, CLI_ACTOR, action, target_type="user", target_id=user.email, details=details)
    db.commit()


def create_user(db: Session, args: argparse.Namespace) -> int:
    if auth_service.find_user(db, args.email) is not None:
        print(f"A user with email {auth_service.normalize_email(args.email)} already exists.", file=sys.stderr)
        return 1
    user, one_time_password = auth_service.create_user(db, args.email, Role(args.role))
    _audit_user_change(db, "user.create", user, {"role": user.role})
    print(f"Created {user.role} {user.email}.")
    print(f"One-time password: {one_time_password}")
    return 0


def disable_user(db: Session, args: argparse.Namespace) -> int:
    user = _existing_user(db, args.email)
    if user is None:
        return 1
    auth_service.disable_user(db, user)
    _audit_user_change(db, "user.disable", user)
    print(f"Disabled {user.email} and ended their sessions.")
    return 0


def reset_mfa(db: Session, args: argparse.Namespace) -> int:
    user = _existing_user(db, args.email)
    if user is None:
        return 1
    auth_service.reset_mfa(db, user)
    _audit_user_change(db, "user.reset_mfa", user)
    print(f"Cleared two-factor authentication for {user.email}. They set it up again at their next login.")
    return 0


def reset_password(db: Session, args: argparse.Namespace) -> int:
    user = _existing_user(db, args.email)
    if user is None:
        return 1
    one_time_password = auth_service.reset_password(db, user)
    _audit_user_change(db, "user.reset_password", user)
    print(f"Reset the password for {user.email} and ended their sessions.")
    print(f"One-time password: {one_time_password}")
    return 0


def issue_token(db: Session, args: argparse.Namespace) -> int:
    user = _existing_user(db, args.email)
    if user is None:
        return 1
    if user.disabled_at is not None or user.must_change_password:
        print(
            f"{user.email} is disabled or still has a one-time password. Sign in through the web first.",
            file=sys.stderr,
        )
        return 1
    token = auth_service.issue_session(db, user, mfa_verified=True)
    _audit_user_change(db, "user.issue_token", user)
    print(token)
    return 0


def _report_chain(report: audit.ChainReport) -> int:
    if report.problem is not None:
        print(f"Audit log BROKEN at seq {report.problem_seq}: {report.problem}")
        print(f"The {report.checked} entries before it are intact.")
        return 2
    print(f"Audit log intact: {report.checked} entries.")
    if report.head_seq is not None:
        print(f"Latest entry: seq {report.head_seq}, hash {report.head_hash}")
        print("Keep this line somewhere outside the server: it is how a truncated log is noticed.")
    return 0


def verify_audit(db: Session, _args: argparse.Namespace) -> int:
    return _report_chain(audit.verify_chain(db))


def snapshot(db: Session, args: argparse.Namespace) -> int:
    target = Path(args.to)
    if target.exists():
        print(f"{target} already exists; a snapshot never overwrites a file.", file=sys.stderr)
        return 1
    create_snapshot(db.get_bind(), target)
    # The copy, not the live file, is what gets uploaded, so the copy is what is checked.
    with sessionmaker(bind=make_engine(f"sqlite:///{target}"))() as copy:
        return _report_chain(audit.verify_chain(copy))


COMMANDS: dict[str, Callable[[Session, argparse.Namespace], int]] = {
    "create-user": create_user,
    "disable-user": disable_user,
    "reset-mfa": reset_mfa,
    "reset-password": reset_password,
    "issue-token": issue_token,
    "verify-audit": verify_audit,
    "snapshot": snapshot,
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create-user")
    create.add_argument("--email", required=True)
    create.add_argument("--role", required=True, choices=[role.value for role in Role])
    for name in ("disable-user", "reset-mfa", "reset-password", "issue-token"):
        commands.add_parser(name).add_argument("--email", required=True)
    commands.add_parser("verify-audit")
    commands.add_parser("snapshot").add_argument("--to", required=True)
    args = parser.parse_args(argv)

    with SessionLocal() as db:
        return COMMANDS[args.command](db, args)


if __name__ == "__main__":
    sys.exit(main())
