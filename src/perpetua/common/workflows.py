from typing import Any, Callable, Dict, Tuple, TypeVar, Generic
from dataclasses import dataclass
import uuid

class Command:
    """Base class for all commands returned by a workflow definition."""
    pass

class ScheduleActivity(Command):
    def __init__(self, activity_name: str, input: Any):
        self.activity_name = activity_name
        self.input = input

class ScheduleSideEffect(Command):
    def __init__(self, target: str, payload: dict, logical_id: int):
        self.target = target
        self.payload = payload
        self.logical_id = logical_id

class CompleteWorkflow(Command):
    def __init__(self, result: Any):
        self.result = result

class FailWorkflow(Command):
    def __init__(self, reason: str):
        self.reason = reason

class AwaitActivityResult(Command):
    """Signals that the workflow is blocked waiting for an activity to complete."""
    pass

class ScheduleTimer(Command):
    def __init__(self, fire_at: Any, logical_id: int):
        self.fire_at = fire_at
        self.logical_id = logical_id

class AwaitTimer(Command):
    def __init__(self, timer_id: str):
        self.timer_id = timer_id

class AwaitSignal(Command):
    def __init__(self, signal_name: str):
        self.signal_name = signal_name

class ConsumeSignal(Command):
    def __init__(self, signal_id: str, signal_name: str, payload: Any):
        self.signal_id = signal_id
        self.signal_name = signal_name
        self.payload = payload

class StartChildWorkflow(Command):
    def __init__(self, workflow_type: str, input: Any, version: str, logical_id: int):
        self.workflow_type = workflow_type
        self.input = input
        self.version = version
        self.logical_id = logical_id

class AwaitChildWorkflow(Command):
    def __init__(self, execution_id: str):
        self.execution_id = execution_id

class EvaluatePatch(Command):
    def __init__(self, patch_id: str):
        self.patch_id = patch_id


class SuspendExecution(Exception):
    """
    Internal control-flow exception.
    Raised by the WorkflowContext to yield a Command back to the engine.
    """
    def __init__(self, command: Command):
        self.command = command

class ChildWorkflowFailed(Exception):
    """Raised when a child workflow fails."""
    pass

class ChildWorkflowCancelled(Exception):
    """Raised when a child workflow is cancelled."""
    pass


@dataclass
class ActivityState:
    name: str
    input: Any
    status: str # "SCHEDULED" | "COMPLETED" | "FAILED"
    scheduled_seq: int
    result: Any = None
    error: str | None = None
    attempt: int = 0

@dataclass
class SideEffectState:
    target: str
    payload: dict
    logical_id: int
    scheduled_seq: int

@dataclass
class TimerState:
    timer_id: str
    status: str # "SCHEDULED" | "FIRED"
    logical_id: int
    fire_at: str | None = None

@dataclass
class ChildWorkflowState:
    execution_id: str
    status: str # "SCHEDULED" | "RUNNING" | "COMPLETED" | "FAILED" | "CANCELLED"
    logical_id: int
    result: Any = None
    error: str | None = None
    workflow_type: str | None = None
    version: str | None = None


class WorkflowStateView:
    """A formal deterministic projection of the workflow execution history."""
    def __init__(
        self,
        execution_id: uuid.UUID,
        workflow_type: str,
        workflow_version: str,
        input: Any,
        activities: list[ActivityState],
        side_effects: list[SideEffectState],
        timers: list[TimerState],
        unconsumed_signals: list[dict],
        consumed_signals: list[dict],
        child_workflows: list[ChildWorkflowState],
        patch_decisions: dict[str, bool] = None,
        is_terminal: bool = False,
        active_wait_type: str | None = None,
        active_wait_key: str | None = None,
    ):
        self.execution_id = execution_id
        self.workflow_type = workflow_type
        self.workflow_version = workflow_version
        self.input = input
        self.activities = activities
        self.side_effects = side_effects
        self.timers = timers
        self.unconsumed_signals = unconsumed_signals
        self.consumed_signals = consumed_signals
        self.child_workflows = child_workflows
        self.patch_decisions = patch_decisions or {}
        self.is_terminal = is_terminal
        self._active_wait_type = active_wait_type
        self._active_wait_key = active_wait_key
        
        # Backward compatibility for old checkpoints, but wait, if it's from __init__ 
        # we can just accept them if provided, or not.
        # Actually, let's just make it explicit parameters:
        
    @property
    def active_wait_type(self) -> str | None:
        return self._active_wait_type
        
    @property
    def active_wait_key(self) -> str | None:
        return self._active_wait_key
        
    @property
    def is_waiting_for_signal(self) -> bool:
        return self._active_wait_type == "Signal"
        
    @property
    def is_waiting_for_timer(self) -> bool:
        return self._active_wait_type == "Timer"
        
    @property
    def is_waiting_for_child(self) -> bool:
        return self._active_wait_type == "Child"

    def to_json(self) -> dict:
        import dataclasses
        return {
            "execution_id": str(self.execution_id),
            "workflow_type": self.workflow_type,
            "workflow_version": self.workflow_version,
            "input": self.input,
            "activities": [dataclasses.asdict(a) for a in self.activities],
            "side_effects": [dataclasses.asdict(s) for s in self.side_effects],
            "timers": [dataclasses.asdict(t) for t in self.timers],
            "unconsumed_signals": self.unconsumed_signals,
            "consumed_signals": self.consumed_signals,
            "child_workflows": [dataclasses.asdict(c) for c in self.child_workflows],
            "patch_decisions": self.patch_decisions,
            "is_terminal": self.is_terminal,
            "active_wait_type": self._active_wait_type,
            "active_wait_key": self._active_wait_key,
        }

    @classmethod
    def from_json(cls, data: dict) -> 'WorkflowStateView':
        return cls(
            execution_id=uuid.UUID(data["execution_id"]),
            workflow_type=data["workflow_type"],
            workflow_version=data["workflow_version"],
            input=data["input"],
            activities=[ActivityState(**a) for a in data["activities"]],
            side_effects=[SideEffectState(**s) for s in data.get("side_effects", [])],
            timers=[TimerState(**t) for t in data["timers"]],
            unconsumed_signals=data["unconsumed_signals"],
            consumed_signals=data["consumed_signals"],
            child_workflows=[ChildWorkflowState(**c) for c in data["child_workflows"]],
            patch_decisions=data.get("patch_decisions", {}),
            is_terminal=data.get("is_terminal", False),
            active_wait_type=data.get("active_wait_type"),
            active_wait_key=data.get("active_wait_key"),
        )

    @classmethod
    def build_from_events(cls, execution: Any, events: list[Any], base_view: 'WorkflowStateView | None' = None) -> 'WorkflowStateView':
        if base_view:
            activities = list(base_view.activities)
            side_effects = list(base_view.side_effects)
            timers = list(base_view.timers)
            unconsumed_signals = list(base_view.unconsumed_signals)
            consumed_signals = list(base_view.consumed_signals)
            child_workflows = list(base_view.child_workflows)
            patch_decisions = dict(base_view.patch_decisions)
            is_terminal = base_view.is_terminal
            active_wait_type = base_view._active_wait_type
            active_wait_key = base_view._active_wait_key
        else:
            activities = []
            side_effects = []
            timers = []
            unconsumed_signals = []
            consumed_signals = []
            child_workflows = []
            patch_decisions = {}
            is_terminal = False
            active_wait_type = None
            active_wait_key = None
        
        # We assume events are ordered by seq
        for e in events:
            # Wait states are only reset when the explicitly awaited event is consumed.
                
            if e.event_type == "ActivityScheduled":
                activities.append(ActivityState(
                    name=e.payload.get("activity"),
                    input=e.payload.get("input"),
                    status="SCHEDULED",
                    scheduled_seq=e.seq
                ))
                active_wait_type = "Activity"
                active_wait_key = str(e.seq)
            elif e.event_type == "SideEffectScheduled":
                side_effects.append(SideEffectState(
                    target=e.payload.get("target"),
                    payload=e.payload.get("payload"),
                    logical_id=e.payload.get("logical_id", 0),
                    scheduled_seq=e.seq
                ))
            elif e.event_type == "ActivityCompleted":
                # Match by explicit related_seq identifier for structural determinism
                related_seq = e.payload.get("related_seq")
                
                if active_wait_type == "Activity" and active_wait_key == str(related_seq):
                    active_wait_type = None
                    active_wait_key = None
                    
                # Fallback for old events that didn't record related_seq (backward compatibility)
                if related_seq is None and activities and activities[-1].status == "SCHEDULED":
                    activities[-1].status = "COMPLETED"
                    activities[-1].result = e.payload.get("result")
                    if active_wait_type == "Activity" and active_wait_key == str(activities[-1].scheduled_seq):
                        active_wait_type = None
                        active_wait_key = None
                else:
                    for activity in activities:
                        if activity.scheduled_seq == related_seq:
                            activity.status = "COMPLETED"
                            activity.result = e.payload.get("result")
                            break
            elif e.event_type == "ActivityTaskFailed":
                related_seq = e.payload.get("related_seq")
                for activity in activities:
                    if activity.scheduled_seq == related_seq:
                        activity.attempt = e.payload.get("attempt", 0)
                        activity.error = e.payload.get("reason")
                        break
            elif e.event_type == "ActivityFailed":
                related_seq = e.payload.get("related_seq")
                for activity in activities:
                    if activity.scheduled_seq == related_seq:
                        activity.status = "FAILED"
                        activity.error = e.payload.get("reason")
                        break
                if active_wait_type == "Activity" and active_wait_key == str(related_seq):
                    active_wait_type = None
                    active_wait_key = None
            elif e.event_type == "TimerScheduled":
                timers.append(TimerState(
                    timer_id=e.payload.get("timer_id"),
                    status="SCHEDULED",
                    logical_id=e.payload.get("logical_id", 0),
                    fire_at=e.payload.get("fire_at")
                ))
                active_wait_type = "Timer"
                active_wait_key = e.payload.get("timer_id")
            elif e.event_type == "TimerFired":
                timer_id = e.payload.get("timer_id")
                for timer in timers:
                    if timer.timer_id == timer_id:
                        timer.status = "FIRED"
                        break
                if active_wait_type == "Timer" and active_wait_key == timer_id:
                    active_wait_type = None
                    active_wait_key = None
            elif e.event_type == "SignalReceived":
                unconsumed_signals.append({
                    "signal_id": str(e.id),
                    "signal_name": e.payload.get("signal_name"),
                    "payload": e.payload.get("payload")
                })
            elif e.event_type == "SignalConsumed":
                signal_id = e.payload.get("signal_id")
                for i, sig in enumerate(unconsumed_signals):
                    if sig["signal_id"] == signal_id:
                        consumed = unconsumed_signals.pop(i)
                        consumed_signals.append(consumed)
                        break
                if active_wait_type == "Signal":
                    active_wait_type = None
                    active_wait_key = None
            elif e.event_type == "SignalWaitStarted":
                active_wait_type = "Signal"
                active_wait_key = e.payload.get("signal_name")
            elif e.event_type == "ChildWorkflowStarted":
                child_workflows.append(ChildWorkflowState(
                    execution_id=e.payload.get("child_execution_id"),
                    status="RUNNING",
                    logical_id=e.payload.get("logical_id", 0),
                    workflow_type=e.payload.get("workflow_type"),
                    version=e.payload.get("version", "1")
                ))
                active_wait_type = "Child"
                active_wait_key = e.payload.get("child_execution_id")
            elif e.event_type == "ChildWorkflowCompleted":
                child_id = e.payload.get("child_execution_id")
                for child in child_workflows:
                    if child.execution_id == child_id:
                        child.status = "COMPLETED"
                        child.result = e.payload.get("result")
                        break
                if active_wait_type == "Child" and active_wait_key == child_id:
                    active_wait_type = None
                    active_wait_key = None
            elif e.event_type == "ChildWorkflowFailed":
                child_id = e.payload.get("child_execution_id")
                for child in child_workflows:
                    if child.execution_id == child_id:
                        child.status = "FAILED"
                        child.error = e.payload.get("error")
                        break
                if active_wait_type == "Child" and active_wait_key == child_id:
                    active_wait_type = None
                    active_wait_key = None
            elif e.event_type == "ChildWorkflowCancelled":
                child_id = e.payload.get("child_execution_id")
                for child in child_workflows:
                    if child.execution_id == child_id:
                        child.status = "CANCELLED"
                        break
                if active_wait_type == "Child" and active_wait_key == child_id:
                    active_wait_type = None
                    active_wait_key = None
            elif e.event_type in ("PatchEvaluated", "PatchRecorded"):
                patch_id = e.payload.get("patch_id")
                enabled = e.payload.get("enabled", e.payload.get("decision", False))
                patch_decisions[patch_id] = enabled
            elif e.event_type in ("WorkflowCompleted", "WorkflowFailed", "non_deterministic_error", "WorkflowCancelled", "WorkflowTimedOut"):
                is_terminal = True
                
        # To handle backward compatibility properly when loading from checkpoints:
        # We assign them directly.
        
        view = cls(
            execution_id=execution.id,
            workflow_type=execution.workflow_type,
            workflow_version=getattr(execution, "workflow_version", "1"),
            input=execution.input,
            activities=activities,
            side_effects=side_effects,
            timers=timers,
            unconsumed_signals=unconsumed_signals,
            consumed_signals=consumed_signals,
            child_workflows=child_workflows,
            patch_decisions=patch_decisions,
            is_terminal=is_terminal,
            active_wait_type=active_wait_type,
            active_wait_key=active_wait_key,
        )
        
        # Explicitly assign private fields just in case
        view._active_wait_type = active_wait_type
        view._active_wait_key = active_wait_key
        
        return view


class WorkflowContext:
    """
    The developer-facing SDK for workflow authoring.
    Provides replay-safe state access and explicit primitives for orchestration.
    """
    def __init__(self, state_view: WorkflowStateView):
        self.state = state_view
        self.input = state_view.input
        self._index = 0
        self._side_effect_index = 0
        self._timer_index = 0
        self._signal_index = 0
        self._child_index = 0

    def patch(self, patch_id: str) -> bool:
        """
        Evaluate a patch deterministically.
        On first evaluation, this will suspend the workflow to record the decision durably.
        On replay, it will synchronously return the recorded decision.
        """
        if patch_id in self.state.patch_decisions:
            return self.state.patch_decisions[patch_id]
        
        raise SuspendExecution(EvaluatePatch(patch_id))
        
    def side_effect(self, target: str, payload: dict) -> None:
        """
        Record a one-way intent for an external side effect.
        Provides at-least-once external delivery via the Outbox without 
        suspending the workflow execution.
        """
        idx = self._side_effect_index
        self._side_effect_index += 1
        
        se_state = next((s for s in self.state.side_effects if s.logical_id == idx), None)
        
        if not se_state:
            raise SuspendExecution(ScheduleSideEffect(target, payload, logical_id=idx))
            
        if se_state.target != target or se_state.payload != payload:
            raise ValueError(
                f"Non-determinism detected at side effect step {idx}: "
                f"workflow requested target={target!r} payload={payload!r}, "
                f"but history recorded target={se_state.target!r} payload={se_state.payload!r}"
            )
            
        # Side effects are fire-and-forget from the workflow's perspective,
        # so we don't await anything. We just return.
        return
        
    def sleep_until(self, fire_at: Any) -> None:
        """Suspend the workflow until the given time."""
        idx = self._timer_index
        self._timer_index += 1
        
        timer_state = next((t for t in self.state.timers if t.logical_id == idx), None)
        
        if not timer_state:
            raise SuspendExecution(ScheduleTimer(fire_at, logical_id=idx))
            
        if timer_state.fire_at is not None and timer_state.fire_at != fire_at.isoformat():
            raise ValueError(
                f"Non-determinism detected at timer step {idx}: "
                f"workflow requested fire_at={fire_at.isoformat()!r}, "
                f"but history recorded fire_at={timer_state.fire_at!r}"
            )
            
        if timer_state.status == "SCHEDULED":
            raise SuspendExecution(AwaitTimer(timer_state.timer_id))
            
        # FIRED
        return

    def wait_for_signal(self, signal_name: str) -> Any:
        """Suspend the workflow until a signal with the given name is received."""
        idx = self._signal_index
        self._signal_index += 1
        
        if idx < len(self.state.consumed_signals):
            recorded_sig = self.state.consumed_signals[idx]["signal_name"]
            if recorded_sig != signal_name:
                raise ValueError(
                    f"Non-determinism detected at signal step {idx}: "
                    f"workflow requested signal={signal_name!r}, "
                    f"but history recorded signal={recorded_sig!r}"
                )
            return self.state.consumed_signals[idx]["payload"]
            
        if self.state.is_waiting_for_signal and self.state.active_wait_key != signal_name:
            raise ValueError(
                f"Non-determinism detected at signal step {idx}: "
                f"workflow requested to wait for signal={signal_name!r}, "
                f"but history recorded active wait for={self.state.active_wait_key!r}"
            )
            
        for sig in self.state.unconsumed_signals:
            if sig["signal_name"] == signal_name:
                raise SuspendExecution(ConsumeSignal(sig["signal_id"], signal_name, sig["payload"]))
        
        raise SuspendExecution(AwaitSignal(signal_name))

    def child_workflow(self, workflow_type: str, input: Any = None, version: str = "1") -> Any:
        """
        Start a child workflow and wait for its result.
        Raises ChildWorkflowFailed or ChildWorkflowCancelled on non-success outcomes.
        """
        idx = self._child_index
        self._child_index += 1
        
        child = next((c for c in self.state.child_workflows if c.logical_id == idx), None)
        
        if not child:
            raise SuspendExecution(StartChildWorkflow(workflow_type, input, version, logical_id=idx))
            
        if child.workflow_type is not None and child.workflow_type != workflow_type:
            raise ValueError(
                f"Non-determinism detected at child step {idx}: "
                f"workflow requested workflow_type={workflow_type!r}, "
                f"but history recorded workflow_type={child.workflow_type!r}"
            )
            
        if child.version is not None and child.version != version:
            raise ValueError(
                f"Non-determinism detected at child step {idx}: "
                f"workflow requested version={version!r}, "
                f"but history recorded version={child.version!r}"
            )
            
        if child.status == "RUNNING" or child.status == "SCHEDULED":
            raise SuspendExecution(AwaitChildWorkflow(child.execution_id))
            
        if child.status == "COMPLETED":
            return child.result
        elif child.status == "FAILED":
            raise ChildWorkflowFailed(child.error or "Child workflow failed")
        elif child.status == "CANCELLED":
            raise ChildWorkflowCancelled("Child workflow was cancelled")

    def activity(self, name: str, args: Any = None) -> Any:
        """
        Schedule an activity or return its completed result during replay.
        """
        idx = self._index
        self._index += 1

        if idx >= len(self.state.activities):
            # We have not yet scheduled this activity in history
            raise SuspendExecution(ScheduleActivity(name, args))

        # We have a scheduled activity in history, verify determinism
        recorded = self.state.activities[idx]
        if recorded.name != name or recorded.input != args:
            raise ValueError(
                f"Non-determinism detected at step {idx}: "
                f"workflow requested activity={name!r} args={args!r}, "
                f"but history recorded activity={recorded.name!r} args={recorded.input!r}"
            )

        if recorded.status == "SCHEDULED":
            # Activity is scheduled but not yet completed
            raise SuspendExecution(AwaitActivityResult())

        # Activity has completed in history, return the result
        # Currently we only handle COMPLETED (no explicit ActivityFailed yet modeled here, but could be added)
        return recorded.result

    def complete(self, result: Any = None) -> None:
        """Complete the workflow execution."""
        raise SuspendExecution(CompleteWorkflow(result))

    def fail(self, reason: str) -> None:
        """Fail the workflow execution."""
        raise SuspendExecution(FailWorkflow(reason))


TInput = TypeVar('TInput')
TOutput = TypeVar('TOutput')

class WorkflowDefinition(Generic[TInput, TOutput]):
    """A formally defined workflow with explicit identity and transition logic."""
    def __init__(
        self,
        name: str,
        fn: Callable[[WorkflowContext], Any],
        version: str = "1",
        input_validator: Callable[[Any], Any] = lambda x: x
    ):
        self.name = name
        self.version = version
        self.fn = fn
        self.input_validator = input_validator


class WorkflowRegistry:
    """Registry to hold and validate workflow definitions."""
    def __init__(self):
        self._workflows: Dict[Tuple[str, str], WorkflowDefinition] = {}

    def register(self, definition: WorkflowDefinition) -> None:
        key = (definition.name, definition.version)
        if key in self._workflows:
            raise ValueError(f"Workflow '{definition.name}' version '{definition.version}' is already registered.")
        self._workflows[key] = definition

    def get(self, name: str, version: str) -> WorkflowDefinition:
        key = (name, version)
        if key not in self._workflows:
            raise KeyError(f"Workflow '{name}' version '{version}' not found in registry.")
        return self._workflows[key]

    def get_latest(self, name: str) -> WorkflowDefinition:
        versions = [v for n, v in self._workflows.keys() if n == name]
        if not versions:
            raise KeyError(f"Workflow '{name}' not found in registry (no versions registered).")
        
        def _sort_key(v: str) -> tuple[int, str]:
            return (0, v) if not v.isdigit() else (1, f"{int(v):010d}")
            
        latest_version = sorted(versions, key=_sort_key)[-1]
        return self._workflows[(name, latest_version)]

    def clear(self) -> None:
        self._workflows.clear()

WORKFLOW_REGISTRY = WorkflowRegistry()


class WorkflowRunner:
    """Executes the workflow definition against a state view to produce a decision command."""
    @staticmethod
    def evaluate(definition: WorkflowDefinition, state_view: WorkflowStateView) -> Command:
        ctx = WorkflowContext(state_view)
        try:
            result = definition.fn(ctx)
            # If the function returns normally without raising SuspendExecution, it's a completion.
            return CompleteWorkflow(result=result)
        except SuspendExecution as exc:
            return exc.command
