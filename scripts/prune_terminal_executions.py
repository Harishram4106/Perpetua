"""
Event-log retention: delete terminal executions older than a cutoff.

The event log grows without bound (every workflow leaves its execution
row, events, tasks, timers, checkpoints, and side-effect records
forever). Terminal executions — COMPLETED / FAILED / CANCELLED /
TIMED_OUT / TERMINATED — are never replayed again, so past whatever
audit window you need they are safe to remove.

Semantics:
- Child rows (events, tasks, timers, side_effects, execution_checkpoints)
  are deleted explicitly — the schema's FKs are NO ACTION, not CASCADE.
- Admin audit rows are PRESERVED: their execution_id is set to NULL so
  the audit trail outlives the pruned execution.
- Parent executions are only pruned once they have no remaining
  children, so parent/child ordering is handled by iterating to a
  fixpoint.
- Deletes run in small batches in separate transactions: the tables are
  never locked for long and a crash mid-run loses only progress.

Usage:
    DATABASE_URL=... python scripts/prune_terminal_executions.py --days 30
    DATABASE_URL=... python scripts/prune_terminal_executions.py --days 30 --dry-run
"""
import argparse
import sys

from sqlalchemy import text

sys.path.insert(0, ".")
from perpetua.common.db import get_session  # noqa: E402

TERMINAL = ["COMPLETED", "FAILED", "CANCELLED", "TIMED_OUT", "TERMINATED"]
BATCH = 500

CANDIDATES_SQL = """
    SELECT id FROM workflow_executions we
    WHERE we.status = ANY(:statuses)
      AND we.updated_at < now() - make_interval(days => :days)
      AND NOT EXISTS (
          SELECT 1 FROM workflow_executions c WHERE c.parent_execution_id = we.id
      )
    LIMIT :batch
    FOR UPDATE SKIP LOCKED
"""


def main() -> int:
    parser = argparse.ArgumentParser(description="Prune terminal executions older than N days")
    parser.add_argument("--days", type=int, required=True, help="retention window in days")
    parser.add_argument("--dry-run", action="store_true", help="count only, delete nothing")
    args = parser.parse_args()

    params = {"statuses": TERMINAL, "days": args.days}

    with get_session() as session:
        eligible = session.execute(text("""
            SELECT count(*) FROM workflow_executions
            WHERE status = ANY(:statuses)
              AND updated_at < now() - make_interval(days => :days)
        """), params).scalar()

    print(f"{eligible} terminal executions older than {args.days} days")
    if args.dry_run or eligible == 0:
        return 0

    deleted = 0
    while True:
        with get_session() as session:
            ids = [r[0] for r in session.execute(
                text(CANDIDATES_SQL), {**params, "batch": BATCH}
            )]
            if not ids:
                break
            id_params = {"ids": ids}
            session.execute(text(
                "UPDATE admin_audit_events SET execution_id = NULL WHERE execution_id = ANY(:ids)"
            ), id_params)
            for child in ("events", "tasks", "timers", "execution_checkpoints", "side_effects"):
                session.execute(text(
                    f"DELETE FROM {child} WHERE execution_id = ANY(:ids)"
                ), id_params)
            session.execute(text(
                "DELETE FROM workflow_executions WHERE id = ANY(:ids)"
            ), id_params)
        deleted += len(ids)
        print(f"  deleted {deleted}/{eligible}", flush=True)

    print(f"done — {deleted} executions pruned; audit rows preserved with NULL execution_id")
    return 0


if __name__ == "__main__":
    sys.exit(main())
