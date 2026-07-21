"""Postgres LISTEN/NOTIFY wake-up channel for task dispatch.

A trigger on the tasks table (migration f31a0000000c) emits
pg_notify('perpetua_tasks', task_type) on every insert. Workers and the
orchestrator block on this channel instead of sleeping a fixed poll
interval, so a new task wakes them in milliseconds. The timeout keeps
the original poll cadence as a fallback for time-driven work (timer and
lease sweeps) and survives any LISTEN failure by degrading to a plain
sleep.
"""
import logging
import os
import time

import psycopg

log = logging.getLogger(__name__)

TASK_CHANNEL = "perpetua_tasks"


def _dsn() -> str:
    # DATABASE_URL is SQLAlchemy-style; libpq wants a plain postgresql:// DSN.
    url = os.environ.get("DATABASE_URL", "postgresql://localhost/perpetua")
    return url.replace("postgresql+psycopg://", "postgresql://")


class TaskListener:
    """Blocks until a task-insert notification arrives or a timeout elapses."""

    def __init__(self, channel: str = TASK_CHANNEL):
        self._channel = channel
        self._conn: psycopg.Connection | None = None
        self._warned = False

    def _ensure_conn(self) -> psycopg.Connection:
        if self._conn is None or self._conn.closed:
            self._conn = psycopg.connect(_dsn(), autocommit=True)
            self._conn.execute(f"LISTEN {self._channel}")
        return self._conn

    def wait(self, timeout: float) -> bool:
        """Return True if woken by a notification, False on timeout.

        Never raises: on any connection problem it falls back to a plain
        sleep so the caller's poll loop keeps its original behavior.
        """
        try:
            conn = self._ensure_conn()
            woken = False
            for _ in conn.notifies(timeout=timeout, stop_after=1):
                woken = True
            if woken:
                # Drain the burst: N inserts queue N notifications, but one
                # wake-up is enough — the caller loops until no work is left.
                for _ in conn.notifies(timeout=0):
                    pass
            self._warned = False
            return woken
        except Exception:
            if not self._warned:
                log.exception("Task LISTEN failed — falling back to plain polling")
                self._warned = True
            try:
                if self._conn is not None:
                    self._conn.close()
            except Exception:
                pass
            self._conn = None
            time.sleep(timeout)
            return False

    def close(self) -> None:
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:
                pass
            self._conn = None
