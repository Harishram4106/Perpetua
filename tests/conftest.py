import os
import uuid
import subprocess
import pytest
from sqlalchemy import create_engine, select, update, text
from sqlalchemy.orm import Session

# ── Auth test keys — must be set BEFORE api.main is imported ──────────────────
# All tests that use the API must include these headers.
import jwt

_TEST_JWT_SECRET = "placeholder-jwt-secret-very-secure-123456"
os.environ.setdefault("PERPETUA_JWT_SECRET", _TEST_JWT_SECRET)

_TEST_USER_KEY = jwt.encode({"sub": "11111111-1111-1111-1111-111111111111", "role": "user", "tenant_id": "test-tenant-123"}, _TEST_JWT_SECRET, algorithm="HS256")
_TEST_ADMIN_KEY = jwt.encode({"sub": "22222222-2222-2222-2222-222222222222", "role": "admin", "tenant_id": "test-tenant-123"}, _TEST_JWT_SECRET, algorithm="HS256")

# Expose as module-level constants for test files to use
TEST_USER_HEADERS = {"Authorization": f"Bearer {_TEST_USER_KEY}"}
TEST_ADMIN_HEADERS = {"Authorization": f"Bearer {_TEST_ADMIN_KEY}"}

from perpetua.common.models import WorkflowExecution, Event, Task, SideEffectCounter


# ==============================================================================
# ENGINE INTERFACE STUBS
# The test scaffolding expects these symbols to exist in the user's engine.
# If they don't exist, the tests will fail on import (which is expected until
# the user implements them).
# ==============================================================================
try:
    # advance_once(session: Session, execution_id: uuid.UUID) -> bool
    # register_workflow(name: str, fn: callable) -> None
    try:
        from perpetua.common.workflows import WORKFLOW_REGISTRY, WorkflowDefinition
        from perpetua.engine import advance_once
        
        def register_workflow(name, fn):
            # Tests might re-register, so unregister if exists
            if name in WORKFLOW_REGISTRY._workflows:
                del WORKFLOW_REGISTRY._workflows[name]
            WORKFLOW_REGISTRY.register(WorkflowDefinition(name=name, fn=fn))
            
    except ImportError:
        # Fallback if the code doesn't have common.workflows
        from perpetua.engine import advance_once
        def register_workflow(*args, **kwargs):
            raise NotImplementedError("WORKFLOW_REGISTRY is missing")
except ImportError:
    def advance_once(*args, **kwargs):
        raise NotImplementedError("engine.advance_once is not implemented")
    def register_workflow(*args, **kwargs):
        raise NotImplementedError("engine.register_workflow is not implemented")


# ==============================================================================
# DATABASE FIXTURES
# ==============================================================================
@pytest.fixture(scope="session", autouse=True)
def db_engine():
    """
    Creates the perpetua_test database, runs alembic migrations,
    yields the engine, and drops the database afterwards.
    """
    # We will connect to the 'postgres' default db to create our test db.
    # PGUSER lets CI point at the service role; locally the OS user role is used.
    import psycopg
    os_user = os.environ.get("PGUSER") or os.environ.get("USER", "postgres")
    conn_info = f"dbname=postgres user={os_user} host=localhost"
    try:
        with psycopg.connect(conn_info, autocommit=True) as conn:
            conn.execute("DROP DATABASE IF EXISTS perpetua_test")
            conn.execute("CREATE DATABASE perpetua_test OWNER perpetua")
    except Exception as e:
        pytest.fail(f"Could not create perpetua_test database: {e}")

    # Set DATABASE_URL for Alembic and tests
    os.environ["DATABASE_URL"] = "postgresql+psycopg://perpetua@localhost/perpetua_test"

    
    # Run alembic migrations
    try:
        subprocess.run(["alembic", "-c", "db/alembic.ini", "upgrade", "head"], check=True, capture_output=True)
    except subprocess.CalledProcessError as e:
        pytest.fail(f"Alembic migration failed: {e.stderr.decode()}")

    engine = create_engine(os.environ["DATABASE_URL"], pool_pre_ping=True)

    # Patch common.db so that the application uses the test database
    import perpetua.common.db
    perpetua.common.db.engine = engine
    perpetua.common.db.SessionLocal.configure(bind=engine)

    yield engine
    engine.dispose()

    # Teardown: drop the test database
    with psycopg.connect(conn_info, autocommit=True) as conn:
        conn.execute("DROP DATABASE IF EXISTS perpetua_test")


@pytest.fixture(scope="function")
def db_session(db_engine):
    """
    Yields a standard SQLAlchemy session. Isolation is handled by the clean_db autouse fixture.
    """
    session = Session(bind=db_engine)
    yield session
    session.commit()
    session.close()


# ==============================================================================
# REPLAY ENGINE HELPERS
# ==============================================================================
@pytest.fixture
def register_workflow_fixture():
    """Provides the register_workflow function."""
    return register_workflow


@pytest.fixture
def start_execution(db_session):
    def _start(workflow_type: str, input_: dict) -> uuid.UUID:
        execution_id = uuid.uuid4()
        execution = WorkflowExecution(
            id=execution_id,
            workflow_type=workflow_type,
            status="RUNNING",
            input=input_,
            current_seq=1,
        )
        db_session.add(execution)
        
        event = Event(
            id=uuid.uuid4(),
            execution_id=execution_id,
            seq=1,
            event_type="WorkflowStarted",
            payload={"input": input_},
        )
        db_session.add(event)
        
        task = Task(
            id=uuid.uuid4(),
            execution_id=execution_id,
            task_type="WORKFLOW_TASK",
            status="PENDING",
        )
        db_session.add(task)
        db_session.commit()
        return execution_id
    return _start


@pytest.fixture
def drive_to_terminal(db_session):
    def _drive(execution_id: uuid.UUID, max_steps: int = 50) -> str:
        for _ in range(max_steps):
            processed = advance_once(db_session, execution_id)
            if not processed:
                # No tasks processed, meaning we are blocked (e.g. waiting for activity)
                break
            
            # Check if terminal
            execution = db_session.get(WorkflowExecution, execution_id)
            if execution.status in ("COMPLETED", "FAILED"):
                return execution.status
                
        else:
            raise RuntimeError(f"drive_to_terminal exceeded max_steps={max_steps}")
            
        execution = db_session.get(WorkflowExecution, execution_id)
        return execution.status
    return _drive


@pytest.fixture
def complete_oldest_activity(db_session):
    def _complete(execution_id: uuid.UUID, result: dict):
        # 1. Claim oldest PENDING ACTIVITY_TASK
        task = db_session.execute(
            select(Task)
            .where(Task.execution_id == execution_id, Task.task_type == "ACTIVITY_TASK", Task.status == "PENDING")
            .order_by(Task.created_at.asc())
            .limit(1)
            .with_for_update()
        ).scalar_one_or_none()
        
        if not task:
            raise RuntimeError("No PENDING ACTIVITY_TASK found to complete")

        # Mirror worker/main.py: lock the execution row before reading/appending.
        execution = db_session.execute(
            select(WorkflowExecution)
            .where(WorkflowExecution.id == execution_id)
            .with_for_update()
        ).scalar_one()

        # Match the ActivityScheduled event by COMMAND INDEX, the same rule
        # engine.WorkflowContext uses: the Nth ActivityCompleted event
        # corresponds to the Nth ActivityScheduled event. The in-flight
        # activity (the one this task is completing) is therefore always at
        # index len(completed_events) — NOT the most recently scheduled
        # event, which only coincides with that index because this engine's
        # structural invariant (at most one outstanding schedule at a time)
        # currently makes them equal. Matching the wrong way here would let
        # this fixture validate the engine's index-matching by coincidence
        # instead of by contract.
        scheduled_events = db_session.execute(
            select(Event)
            .where(Event.execution_id == execution_id, Event.event_type == "ActivityScheduled")
            .order_by(Event.seq.asc())
        ).scalars().all()
        completed_events = db_session.execute(
            select(Event)
            .where(Event.execution_id == execution_id, Event.event_type == "ActivityCompleted")
            .order_by(Event.seq.asc())
        ).scalars().all()
        idx = len(completed_events)
        activity_name = scheduled_events[idx].payload.get("activity", "Unknown")

        # Mirror worker/main.py: derive next_seq from the event log (source
        # of truth), never from execution.current_seq (write-only cache).
        last_seq = db_session.execute(
            select(Event.seq)
            .where(Event.execution_id == execution_id)
            .order_by(Event.seq.desc())
            .limit(1)
        ).scalar_one()
        seq_started = last_seq + 1
        seq_completed = last_seq + 2

        db_session.add(Event(
            id=uuid.uuid4(), execution_id=execution_id, seq=seq_started,
            event_type="ActivityStarted", payload={"activity": activity_name}
        ))
        db_session.add(Event(
            id=uuid.uuid4(), execution_id=execution_id, seq=seq_completed,
            event_type="ActivityCompleted", payload={"activity": activity_name, "result": result, "related_seq": task.related_seq}
        ))

        # Mirror worker/main.py: exactly-once side effect bookkeeping.
        db_session.execute(
            update(SideEffectCounter)
            .where(SideEffectCounter.id == 1)
            .values(count=SideEffectCounter.count + 1)
        )

        execution.current_seq = seq_completed

        # Enqueue next WORKFLOW_TASK
        db_session.add(Task(
            id=uuid.uuid4(), execution_id=execution_id,
            task_type="WORKFLOW_TASK", status="PENDING"
        ))

        task.status = "DONE"
        db_session.commit()
        
    return _complete


@pytest.fixture(scope="function", autouse=True)
def clean_db(db_engine):
    with db_engine.begin() as conn:
        conn.execute(text("TRUNCATE TABLE tasks, events, workflow_executions, side_effects, billing_subscriptions, organization_quotas, organization_members, api_keys, organizations, users RESTART IDENTITY CASCADE"))
        conn.execute(text("UPDATE side_effect_counter SET count = 0"))
        
        # Add test organizations (needed for foreign key constraints in workflow_executions and organization_members)
        conn.execute(text("INSERT INTO organizations (id, name) VALUES ('test-tenant-123', 'Test Tenant 123')"))
        conn.execute(text("INSERT INTO organizations (id, name) VALUES ('tenant-a', 'Tenant A')"))
        conn.execute(text("INSERT INTO organizations (id, name) VALUES ('tenant-b', 'Tenant B')"))
        conn.execute(text("INSERT INTO organizations (id, name) VALUES ('tenant-admin', 'Tenant Admin')"))
        conn.execute(text("INSERT INTO organizations (id, name) VALUES ('other_tenant', 'Other Tenant')"))
        
        # Seed test users (using valid UUIDs)
        test_user_id = '11111111-1111-1111-1111-111111111111'
        test_admin_id = '22222222-2222-2222-2222-222222222222'
        
        conn.execute(text(f"INSERT INTO users (id, email, password_hash, is_verified) VALUES ('{test_user_id}', 'user@test.com', 'dummy', 1)"))
        conn.execute(text(f"INSERT INTO users (id, email, password_hash, is_verified) VALUES ('{test_admin_id}', 'admin@test.com', 'dummy', 1)"))
        
        # Link users to organizations so authorization doesn't fail
        member1_id = str(uuid.uuid4())
        member2_id = str(uuid.uuid4())
        member3_id = str(uuid.uuid4())
        conn.execute(text(f"INSERT INTO organization_members (id, organization_id, user_id, role) VALUES ('{member1_id}', 'test-tenant-123', '{test_user_id}', 'member')"))
        conn.execute(text(f"INSERT INTO organization_members (id, organization_id, user_id, role) VALUES ('{member2_id}', 'test-tenant-123', '{test_admin_id}', 'admin')"))
        conn.execute(text(f"INSERT INTO organization_members (id, organization_id, user_id, role) VALUES ('{member3_id}', 'tenant-a', '{test_user_id}', 'admin')"))
