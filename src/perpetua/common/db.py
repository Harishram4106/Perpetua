"""SQLAlchemy engine and session factory shared by all processes."""
import os
from contextlib import contextmanager

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session

load_dotenv()

DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite:///:memory:")

engine_kwargs = {"pool_pre_ping": True}
if not DATABASE_URL.startswith("sqlite"):
    engine_kwargs["pool_size"] = 5
    engine_kwargs["max_overflow"] = 10

engine = create_engine(DATABASE_URL, **engine_kwargs)

SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)


def get_db_dependency() -> Session:
    """FastAPI dependency form of get_session (plain generator, not a contextmanager)."""
    with get_session() as session:
        yield session


@contextmanager
def get_session() -> Session:
    """Yield a SQLAlchemy session; commit on success, rollback on error."""
    session: Session = SessionLocal()
    try:
        yield session
        from perpetua.common.invariants import validate_session_state
        validate_session_state(session)
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
