from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import func, select, text
from sqlalchemy.orm import sessionmaker

from app.audit.chain import GENESIS_HASH
from app.audit.service import Actor, record, record_failure, verify_chain
from app.db.models import AuditLogORM
from app.db.session import Base, make_engine

ACTOR = Actor(user_id=7, email="ann@lab.example", ip="10.0.0.5")


def _append_three(db) -> None:
    record(db, ACTOR, "incident.create", target_type="incident", target_id="INC-1")
    record(db, ACTOR, "import.cases", target_type="incident", target_id="INC-1", details={"rows": 4})
    record(db, ACTOR, "analysis.run", target_type="incident", target_id="INC-1")
    db.commit()


def test_entries_form_a_chain_from_the_genesis_hash(db_session):
    _append_three(db_session)

    entries = db_session.scalars(select(AuditLogORM).order_by(AuditLogORM.seq)).all()

    assert [entry.seq for entry in entries] == [1, 2, 3]
    assert entries[0].prev_hash == GENESIS_HASH
    assert entries[1].prev_hash == entries[0].hash
    assert entries[2].prev_hash == entries[1].hash
    assert entries[1].details == {"rows": 4}
    assert entries[0].actor_email == "ann@lab.example" and entries[0].ip == "10.0.0.5"


def test_verify_reports_an_intact_chain_and_its_head(db_session):
    _append_three(db_session)

    report = verify_chain(db_session)

    assert report.problem is None
    assert report.checked == 3
    assert report.head_seq == 3
    assert report.head_hash == db_session.scalar(select(AuditLogORM.hash).where(AuditLogORM.seq == 3))


def test_verify_reports_an_empty_log_as_intact(db_session):
    report = verify_chain(db_session)

    assert report.problem is None and report.checked == 0 and report.head_seq is None


def test_verify_detects_a_changed_entry(db_session):
    _append_three(db_session)
    db_session.execute(text("UPDATE audit_log SET details = '{\"rows\": 999}' WHERE seq = 2"))
    db_session.commit()

    report = verify_chain(db_session)

    assert report.problem_seq == 2
    assert "hash" in report.problem


def test_verify_detects_an_entry_deleted_from_the_middle(db_session):
    _append_three(db_session)
    db_session.execute(text("DELETE FROM audit_log WHERE seq = 2"))
    db_session.commit()

    report = verify_chain(db_session)

    assert report.problem_seq == 3
    assert "sequence" in report.problem


def test_verify_detects_a_rewritten_hash(db_session):
    _append_three(db_session)
    db_session.execute(text("UPDATE audit_log SET hash = :forged WHERE seq = 2"), {"forged": "f" * 64})
    db_session.commit()

    report = verify_chain(db_session)

    assert report.problem_seq == 2


def test_record_failure_discards_the_request_work_but_keeps_the_audit_row(db_session):
    record(db_session, ACTOR, "incident.create", target_type="incident", target_id="INC-LOST")

    record_failure(db_session, ACTOR, "import.cases", outcome="error", target_type="incident", target_id="INC-1")

    rows = db_session.scalars(select(AuditLogORM)).all()
    assert [(row.seq, row.action, row.outcome) for row in rows] == [(1, "import.cases", "error")]


def test_concurrent_appends_never_fork_the_chain(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path / 'chain.db'}")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)

    def append_many(worker: int) -> None:
        for index in range(50):
            with session_factory() as db:
                # A read first, like every request, before the append.
                db.scalar(select(func.count()).select_from(AuditLogORM))
                record(db, Actor(user_id=None, email=f"worker-{worker}"), "test.append", details={"index": index})
                db.commit()

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(append_many, range(4)))

    with session_factory() as db:
        report = verify_chain(db)
    assert report.problem is None
    assert report.checked == 200
