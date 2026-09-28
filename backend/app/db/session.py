import os

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool


class Base(DeclarativeBase):
    pass


def make_engine(database_url: str):
    connect_args = {}
    extra_kwargs = {}
    if database_url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
        if database_url == "sqlite:///:memory:":
            extra_kwargs["poolclass"] = StaticPool
    engine = create_engine(database_url, connect_args=connect_args, **extra_kwargs)
    if database_url.startswith("sqlite"):
        _begin_immediate(engine)
    return engine


def _begin_immediate(engine) -> None:
    # Every request appends to the audit chain, which reads the chain head
    # first. Taking SQLite's write lock at BEGIN means two requests can never
    # read the same head and fork the chain.
    @event.listens_for(engine, "connect")
    def _let_sqlalchemy_emit_begin(dbapi_connection, _connection_record):
        dbapi_connection.isolation_level = None

    @event.listens_for(engine, "begin")
    def _begin(connection):
        connection.exec_driver_sql("BEGIN IMMEDIATE")


DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite:///./corrected_result_impact_triage.db")
engine = make_engine(DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db() -> Session:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
