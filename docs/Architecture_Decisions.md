# Design decisions

## Activity matching is by command index, not by name or recency

`engine.WorkflowContext.activity()` matches a replayed call to its recorded
`ActivityScheduled` event by index (the Nth call ↔ the Nth scheduled event),
not by activity name and not by "most recently scheduled." Two calls to the
same-named activity with different args are still tracked as distinct
events (`tests/test_replay.py::test_same_named_activities`).

Index-matching is contractually correct but currently behaviorally
indistinguishable from last-scheduled-matching, because this engine
enforces a single-outstanding-schedule invariant: `ctx.activity()` raises a
`_WorkflowBlocked` signal the instant it reaches an unresolved call, so
there is never more than one `ActivityScheduled` event without a matching
`ActivityCompleted`. Under that invariant, "index `len(completed)`" and
"the most recently scheduled event" are the same event, provably, not
coincidentally — so no test against the current engine can exercise the
difference between the two matching rules.

`tests/conftest.py::complete_oldest_activity` matches by index anyway (not
by `scheduled_events[-1]`) to stay correct across a future change: the day
parallel/concurrent activity scheduling is added, index-matching becomes
both load-bearing and newly testable, and the fixture already matching the
real contract is what prevents a silent break at that moment. This is
written to the contract, not to today's observable behavior.

## Suspend/resume control flow uses typed exceptions carrying their payload

`WorkflowContext.activity()` replays a plain synchronous workflow function.
The only way to pause that function mid-call — to hand control back to
`advance_once` when a result isn't available yet, or when a new activity
needs scheduling — is to raise out of it. There is no other control-flow
mechanism available to a plain synchronous call.

The first version used a single generic `_Suspend` exception for both
"awaiting an activity result" and "found a new command to schedule,"
disambiguated after the fact by checking a mutable `ctx.new_command`
attribute that `activity()` had set as a side effect before raising. That
decoupled the *reason* for pausing from the *signal* that a pause
happened, and required the reader to cross-reference mutable state to
reconstruct which case they were in.

This was replaced with two exception subclasses of `_WorkflowBlocked`,
each named for its reason and each carrying its own payload:
`_AwaitingActivityResult` (no payload — nothing new to append) and
`_NewActivityCommand(name, activity_args)` (carries what to schedule).
`advance_once` now has one `except` block per reason; there is no
side-channel attribute to check. The pause-reason and the signal stay
joined in one object instead of being split across an exception and a
mutable field.

One landmine found while making this change, worth keeping as a note:
`_NewActivityCommand.__init__` originally stored its payload as
`self.args`, which collides with `BaseException.args` — a reserved
attribute (a tuple, used for `repr`/`str`). Assigning a non-tuple value to
it raises `TypeError` at construction. The payload attribute is named
`activity_args` instead. Any exception subclass carrying custom
constructor arguments should avoid the name `args`.

## Phase 3: crash recovery is a proof, not new production logic

`common.db.get_session()` wraps an entire `run_once` step (claim → run
activity → append events → increment `side_effect_counter` → enqueue next
task → mark task DONE) in one transaction, committed once at the end. This
means crash-atomicity is already a structural property of the current
design — a process killed at any point before that commit produces zero
durable effect from that step, and the task/execution rows revert to
whatever was last actually committed. No reaper or lease mechanism is
needed for this failure mode, and none was built. `tests/test_crash_recovery.py`
exists to *prove* that structural claim under a real kill, not to add
recovery logic.

The `lease_owner` / `lease_expires_at` / `attempt` columns already in the
`tasks` schema are unused and belong to a different concurrency model —
claim-then-work-across-multiple-transactions, for activities too
slow/external to hold inside one DB transaction, where a reaper reclaims
leases from processes that died mid-work. The current worker/orchestrator
don't use that model; they claim and complete a step in one transaction.
Those columns come alive only if/when activities move to that different
model — exercising them now would mean building a different feature, not
demonstrating this one.

**Crash-injection hook** (`worker.main._crash_before_commit_if_armed`,
gated by `PERPETUA_CRASH_BEFORE_COMMIT=1`, fails closed on any other
value): positioned as the LAST statement in `run_once`, after every
mutation and immediately before the caller's transaction would commit.
This is the only window worth testing. Killing *before* any mutation
(e.g. right after claiming the task) is trivially safe under any
transactional design and proves nothing — there's nothing yet to roll
back. Killing after all mutations but before commit is the window where,
if the transaction were not atomic, you'd see a durable side effect
(`side_effect_counter` incremented) with no recorded completion — the
actual corruption state. Proving that state doesn't occur is the Phase 3
claim.

**What this does not prove:** effectively-once for an external side
effect that commits separately from its completion event.
`EchoActivity`'s side effect (the counter increment) is welded into the
same transaction as its `ActivityCompleted` event, so it structurally
cannot produce a "side effect ran, no completion recorded" state — the
real at-least-once/idempotency gap that requires dedup logic. That state
needs an activity whose side effect commits independently of its event.
This codebase doesn't have one yet; building it and demonstrating
idempotent retry is Phase 4's job, not this one.

**Test infrastructure note:** `tests/test_crash_recovery.py` cannot reuse
the `db_session` fixture used everywhere else, because that fixture gives
test isolation by wrapping each test in a connection-level transaction
that is *only ever rolled back* — a separate subprocess on its own
connection would see none of that data. The crash test uses `db_engine`
directly, commits its setup for real, spawns a genuine child process
(killed with `SIGKILL`, not a catchable signal, and not an in-process
`os._exit()`, which would take down the test runner too), and cleans up
via explicit delete-by-id. Verified negatively as well as positively: with
the crash hook temporarily disabled, the test fails with the intended
"crash hook did not fire" diagnostic rather than passing vacuously.

**Platform assumption:** `proc.returncode == -signal.SIGKILL` relies on
POSIX semantics (a process killed by signal N reports exit code `-N` to
`waitpid`). This holds on Linux/macOS, which is this project's environment,
but is not portable to Windows without changing how the child's death is
checked.

**Why "zero events survived the kill" is proof, not an assumption:** the
hook's *position* (last statement before `run_once` returns) is a claim
about where in the source the kill happens — it doesn't, by itself, prove
the transaction was still open in Postgres at that instant (an unexpected
autocommit setting or an early flush-as-commit could in principle make
this wrong). The test doesn't need to trust that claim separately: if the
transaction had already committed before the kill, at least the
`ActivityStarted`/`ActivityCompleted` events would have survived it. The
assertion that zero of them exist after the kill *is* the proof that the
transaction was genuinely uncommitted at kill time — the hook's placement
is confirmed by the outcome, not assumed from the source position.

## Phase 4: idempotency requires an activity whose side effect is NOT welded to its event

Phase 3 proved `EchoActivity`'s side effect (`side_effect_counter`) can
never be duplicated or lost, because it commits in the same transaction as
its `ActivityCompleted` event — atomic by construction. That same property
means `EchoActivity` structurally cannot produce the state idempotency
exists to handle: side effect durable, completion not recorded. There is
no interleaving of that activity that yields it. Demonstrating
at-least-once + idempotency = effectively-once required a second activity
that deliberately does NOT have this property.

**`ChargeActivity`** is that activity. Its side effect commits in its own
transaction — a row in the new `side_effects` table, unique on
`idempotency_key` (`execution_id:related_seq`) — separately from the
transaction that records `ActivityStarted`/`ActivityCompleted`. This is an
intentional relaxation of the single-transaction invariant hardened across
Phases 1-3, scoped to this one activity path. `EchoActivity`'s path is
untouched.

**Two-step worker dispatch**, instead of one atomic step:
1. Claim (`PENDING` -> `RUNNING`) + upsert the `side_effects` row via
   `INSERT ... ON CONFLICT (idempotency_key) DO NOTHING`, then always
   re-`SELECT` the row (whether this call just inserted it or lost a race
   to a concurrent claim on the same key) + commit. The task is
   deliberately left `RUNNING`, not `DONE`.
2. A later `run_once` call notices a `RUNNING` `ACTIVITY_TASK` whose
   `side_effects` row already exists, reads that row's result (never
   re-executes the activity), appends the events, and marks the task
   `DONE`.

**Race-safety of the upsert, and its actual limit:** the first version of
step 1 was check-then-insert (`SELECT`, then `INSERT` if absent) — a
time-of-check-to-time-of-use gap. Two callers claiming the same
`idempotency_key` concurrently could both pass the check before either
committed, and both attempt the insert; the unique constraint would then
reject the loser with `UniqueViolation`, an unhandled exception, not a
graceful dedup. Under this system's current control flow (one
`ACTIVITY_TASK` row per scheduled activity, claimed via `SKIP LOCKED`,
which serializes claims of that one row) this race cannot actually fire —
but that was "correct by accident of control flow," the exact pattern
flagged and rejected earlier for the lock question and the fixture
audit. It's fixed properly instead: `INSERT ... ON CONFLICT DO NOTHING`
plus an unconditional re-`SELECT` is atomic at the database level and
race-safe regardless of caller count, verified directly with 5 real
threads racing the same key via a `threading.Barrier` to force actual
concurrent overlap — zero errors, exactly one row survived.

**The general principle, stated precisely:** `ON CONFLICT DO NOTHING` +
re-`SELECT` makes *recording* the side effect idempotent — exactly one
`side_effects` row, no matter how many callers race. It does NOT make
*producing* the side effect idempotent — nothing here stops
`run_charge_activity()` itself from being invoked twice by two racers
before either commits. For `ChargeActivity`, those two things (recording
and producing) coincide, because producing is a pure computation with no
observable effect outside its return value — a duplicate computation is
invisible. For a genuinely external side effect (an HTTP call to an actual
payment processor), they do NOT coincide: a duplicate *production* is a
duplicate real-world call — a second charge — regardless of how clean the
*recording* is afterward. `ON CONFLICT` on the row would still correctly
dedup to one row, but only after both processor calls had already
happened, which is too late.

The correct pattern for a genuinely external effect is claim-then-execute,
not execute-then-record: durably insert (or reserve) the idempotency-keyed
row *before* making the external call, so a losing racer sees the
existing claim and skips the call entirely rather than making it and
discovering the duplication afterward. This codebase does execute-then-
record, which is only sound because its side effect is pure. That is the
exact seam between this demo's idempotency story and a production one:
**this design dedups the record of the side effect, not the side effect
itself; the two are indistinguishable here only because the side effect
has no external, unrepeatable action to duplicate.**

**Why a `RUNNING` `ACTIVITY_TASK` is always safely resumable, without a
lease/reaper mechanism:** `EchoActivity`'s path holds its execution-row
lock for its entire transaction, so a `RUNNING` row is never visible to a
`SKIP LOCKED` query while genuinely in progress — the only way a `RUNNING`
`ACTIVITY_TASK` becomes visible again is if the process that set it
`RUNNING` already committed and exited (crashed or not). `run_once`'s
second claim query (`RUNNING` + `SKIP LOCKED`) relies on exactly this: it
only ever sees rows nobody currently holds the lock on. This is why the
`lease_owner`/`lease_expires_at`/`attempt` columns still aren't used —
they'd be needed if a worker held a `RUNNING` task across a slow *external*
call without committing in between; here, step 1 always commits before
returning, so `SKIP LOCKED` alone is sufficient mutual exclusion for step
2's claim.

**Schema addition:** `tasks.related_seq` (the seq of the
`ActivityScheduled` event a task was created for, set by `engine.py` when
the task is created) lets the worker derive a stable idempotency key
without re-deriving index-matching logic. `side_effects` table: durable,
idempotency-keyed side-effect record, unique on `idempotency_key`.

**Verification, mirroring the Phase 3 discipline:**
- A real subprocess runs step 1 for real (committing the side effect for
  real, not simulated) and is `SIGKILL`ed immediately after, before it can
  ever attempt step 2 — proving the crash-B state (`side_effects` row
  exists, no `ActivityCompleted` event, task stuck `RUNNING`) is reached
  by an actual abrupt death, not assumed.
- The dedup claim is exercised through the **public** `run_once` interface
  — a second `ACTIVITY_TASK` row is added with the same `related_seq`
  (modeling a duplicate claim/dispatch), not by calling internal step
  functions directly — and asserted to produce zero additional
  `side_effects` rows.
- Verified negatively, twice. First, against the original check-then-insert
  version: disabling the check caused a `UniqueViolation` from the
  database's own unique constraint — proof the constraint was doing real
  work, not just documentation. That finding was initially mislabeled as
  "two independent layers of dedup"; it's more precisely "the app-level
  check alone was not race-safe, and the constraint is what stopped a race
  from silently double-executing the side effect." Second, against the
  fixed `ON CONFLICT DO NOTHING` version: 5 real threads racing the same
  idempotency_key produced zero errors and exactly one row — the fix
  removed the gap rather than just detecting it.
- Verified the reclaim-after-kill path, not just the dedup-on-duplicate-
  claim path: `worker.run_once`'s step-2 query filters only on
  `task_type` + `status == "RUNNING"`, with no worker-identity column, so
  a task left `RUNNING` by a process that died between step 1 and step 2
  is reclaimable by *any* subsequent `run_once` call, not just the same
  worker resuming itself. `tests/test_idempotency.py` proves this
  concretely: the subprocess that ran step 1 is `SIGKILL`ed and dead by
  the time step 2 runs, in a genuinely separate connection/session —
  confirmed to leave exactly one `side_effects` row (not zero — orphaned,
  not two — double-charged) after the reclaim.
- Verified that the "completion carries the ORIGINAL result" assertion
  isn't passing by coincidence (the activity is otherwise deterministic,
  so recomputing would give the same answer): temporarily made step 2
  recompute with a deliberately different input and confirmed the
  assertion fails on the mismatch, proving the test actually checks that
  step 2 reads the committed row rather than re-executing.

## Phase 27 — Wakeup Correctness Contract & Lost-Wakeup Defense

- **Wakeup Invariant**: If a new wakeup-producing event (e.g. SignalReceived, TimerFired, ActivityCompleted, ChildWorkflowCompleted) is durably recorded for a RUNNING execution, the system must guarantee a reevaluation path.
- **Reconciliation Lost-Wakeup Detection**: Added Pass 6 to the reconciliation sweep. It inspects all RUNNING executions:
  - If a PENDING workflow task already exists, or there is an active activity task in progress/retry-backoff, the execution is exempt.
  - If the execution's state view is currently waiting for a Signal, Timer, Activity, or Child, but the corresponding event has resolved in history, it identifies a lost wakeup.
  - If the execution has no active wait, but no workflow or activity tasks are pending/running (stranded), it identifies a lost wakeup.
  - For any detected lost wakeup, the reconciler automatically enqueues a new PENDING `WORKFLOW_TASK` and records a `MISSING_WORKFLOW_WAKEUP` finding.
- **Idempotency**: Running reconciliation sweep repeatedly remains strictly idempotent because `enqueue_workflow_task_if_needed` guards against adding duplicate pending tasks.

## Phase 28 — Workflow Task Lease Safety, Reclaim Correctness, and Crash Boundary Hardening

- **Single-Advancer Serialization**: Enabled strict single-advancer enforcement via `with_for_update` row locks on the `WorkflowExecution` row.
- **Fail-Fast Lease check**: Added `check_lease()` immediately after locking the `WorkflowExecution` row to reject hijacked tasks as early as possible.
- **Stale Runner Sequence check**: Stored the current sequence `current_seq` when claiming a task in `task.related_seq`. If the execution sequence has already advanced beyond the task's starting sequence (i.e. `task.related_seq < execution.current_seq`) when locked, the task is marked `DONE` and safely skipped without re-evaluating or appending new events.

## Phase 30 — Final Closeout / Ship-Readiness / No-Loose-Ends Pass

- **Terminal-Safety Hardening at Application Level**: Implemented checks in `enqueue_workflow_task_if_needed` to refuse enqueuing tasks for terminal executions, preventing unnecessary SQLAlchemy transaction abortions and keeping DB state clean.
- **Deduplication of Parent Wakeups**: Configured parent-wakeup enqueuing (`_wake_up_parent`) to route through `enqueue_workflow_task_if_needed`, ensuring parent executions are never polluted with duplicate pending workflow tasks on child completion.

## Phase Final — End-to-End Ship Completion / All Loose Ends / Zero-Fluff Closeout

- **Robust API Observability**: Hardened `get_execution` to gracefully handle Null state views, preventing HTTP 500 crashes when re-hydrating corrupted checkpoints.
- **SQLAlchemy Dependency Order Hardening**: Added explicit `relationship` declarations between child entities (e.g. `Timer`) and `WorkflowExecution` to force correct insert order dependencies and avoid database foreign key violations during session flushes.
- **Self-Healing Entity Drift**: Configured the reconciler to auto-repair execution terminal status mismatches, activity task status drifts, and timer pending drifts, aligning all database entity states with the event log source of truth.



