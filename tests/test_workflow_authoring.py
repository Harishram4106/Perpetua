import uuid
import pytest

from perpetua.common.workflows import (
    ActivityState, WorkflowStateView, WorkflowRunner,
    WorkflowContext, WorkflowDefinition, WorkflowRegistry,
    ScheduleActivity, CompleteWorkflow, FailWorkflow, AwaitActivityResult
)
from perpetua.workflows.branching_demo import branching_demo_fn, validate_branching_input

class DummyEvent:
    def __init__(self, event_type, seq, payload=None):
        self.event_type = event_type
        self.seq = seq
        self.payload = payload or {}

class DummyExecution:
    def __init__(self, id, workflow_type, input_data, workflow_version="1"):
        self.id = id
        self.workflow_type = workflow_type
        self.workflow_version = workflow_version
        self.input = input_data

def test_registry_registration_and_duplicate_rejection():
    registry = WorkflowRegistry()

    def dummy_fn(ctx: WorkflowContext) -> None:
        pass

    def1 = WorkflowDefinition(name="test_wf", version="1", fn=dummy_fn)
    registry.register(def1)

    assert registry.get("test_wf", "1") is def1

    def2 = WorkflowDefinition(name="test_wf", version="1", fn=dummy_fn)
    with pytest.raises(ValueError, match="already registered"):
        registry.register(def2)

    with pytest.raises(KeyError, match="not found"):
        registry.get("missing_wf", "1")


def test_registry_version_isolation():
    registry = WorkflowRegistry()

    def dummy_fn(ctx: WorkflowContext) -> None:
        pass

    def1 = WorkflowDefinition(name="test_wf", version="1", fn=dummy_fn)
    def2 = WorkflowDefinition(name="test_wf", version="2", fn=dummy_fn)
    registry.register(def1)
    registry.register(def2)

    assert registry.get("test_wf", "1") is def1
    assert registry.get("test_wf", "2") is def2
    assert registry.get("test_wf", "1") is not registry.get("test_wf", "2")


def test_structural_projection_from_events():
    """Verify that build_from_events structurally maps ActivityCompleted using related_seq."""
    ex = DummyExecution(uuid.uuid4(), "test_wf", {})
    events = [
        DummyEvent("WorkflowStarted", 1),
        DummyEvent("ActivityScheduled", 2, {"activity": "Act1", "input": {"v": 1}}),
        DummyEvent("ActivityStarted", 3, {"activity": "Act1"}),
        # Activity 2 scheduled before Activity 1 completes
        DummyEvent("ActivityScheduled", 4, {"activity": "Act2", "input": {"v": 2}}),
        # Activity 1 completes (related_seq = 2)
        DummyEvent("ActivityCompleted", 5, {"activity": "Act1", "result": 100, "related_seq": 2}),
    ]
    
    view = WorkflowStateView.build_from_events(ex, events)
    assert len(view.activities) == 2
    assert view.activities[0].name == "Act1"
    assert view.activities[0].scheduled_seq == 2
    assert view.activities[0].status == "COMPLETED"
    assert view.activities[0].result == 100

    assert view.activities[1].name == "Act2"
    assert view.activities[1].scheduled_seq == 4
    assert view.activities[1].status == "SCHEDULED"


def test_workflow_determinism():
    """Given the same execution history, workflow definition should produce the same command."""
    def test_workflow(ctx: WorkflowContext) -> None:
        res1 = ctx.activity("Act1", {"v": 1})
        res2 = ctx.activity("Act2", {"v": res1})
        ctx.complete(res2)

    wf_def = WorkflowDefinition(name="test_wf", version="1", fn=test_workflow)
    ex_id = uuid.uuid4()

    # State 1: Nothing scheduled yet
    view1 = WorkflowStateView(ex_id, "test_wf", "1", None, [], [], [], [], [], [])
    cmd = WorkflowRunner.evaluate(wf_def, view1)
    assert isinstance(cmd, ScheduleActivity)
    assert cmd.activity_name == "Act1"

    # State 2: Act1 scheduled but not completed
    view2 = WorkflowStateView(ex_id, "test_wf", "1", None, [
        ActivityState("Act1", {"v": 1}, "SCHEDULED", scheduled_seq=2)
    ], [], [], [], [], [])
    cmd = WorkflowRunner.evaluate(wf_def, view2)
    assert isinstance(cmd, AwaitActivityResult)

    # State 3: Act1 completed, Act2 not scheduled
    view3 = WorkflowStateView(ex_id, "test_wf", "1", None, [
        ActivityState("Act1", {"v": 1}, "COMPLETED", scheduled_seq=2, result=2)
    ], [], [], [], [], [])
    cmd = WorkflowRunner.evaluate(wf_def, view3)
    assert isinstance(cmd, ScheduleActivity)
    assert cmd.activity_name == "Act2"
    assert cmd.input == {"v": 2}

    # State 4: Act1 completed, Act2 completed
    view4 = WorkflowStateView(ex_id, "test_wf", "1", None, [
        ActivityState("Act1", {"v": 1}, "COMPLETED", scheduled_seq=2, result=2),
        ActivityState("Act2", {"v": 2}, "COMPLETED", scheduled_seq=3, result=3)
    ], [], [], [], [], [])
    cmd = WorkflowRunner.evaluate(wf_def, view4)
    assert isinstance(cmd, CompleteWorkflow)
    assert cmd.result == 3


def test_branching_determinism():
    """Prove that branching_demo_fn chooses deterministic branches based on history."""
    wf_def = WorkflowDefinition(name="branching_demo", version="1", fn=branching_demo_fn)
    ex_id = uuid.uuid4()

    # Branch 1: In Stock
    view_instock = WorkflowStateView(ex_id, "branching_demo", "1", {"item_id": "test"}, [
        ActivityState("CheckInventory", {"item_id": "test"}, "COMPLETED", scheduled_seq=2, result={"in_stock": True, "price": 50})
    ], [], [], [], [], [])
    cmd1 = WorkflowRunner.evaluate(wf_def, view_instock)
    assert isinstance(cmd1, ScheduleActivity)
    assert cmd1.activity_name == "ChargeActivity"
    assert cmd1.input == {"amount": 50}

    # Branch 2: Out of Stock
    view_out_of_stock = WorkflowStateView(ex_id, "branching_demo", "1", {"item_id": "test"}, [
        ActivityState("CheckInventory", {"item_id": "test"}, "COMPLETED", scheduled_seq=2, result={"in_stock": False})
    ], [], [], [], [], [])
    cmd2 = WorkflowRunner.evaluate(wf_def, view_out_of_stock)
    assert isinstance(cmd2, FailWorkflow)
    assert cmd2.reason == "Item is out of stock"


def test_input_validation():
    """Prove that the input validator rejects invalid payload structure."""
    with pytest.raises(ValueError, match="Missing 'item_id'"):
        validate_branching_input({"wrong_key": "val"})

    with pytest.raises(ValueError, match="Input must be a dictionary"):
        validate_branching_input(["list"])

    assert validate_branching_input({"item_id": "123"}) == {"item_id": "123"}


def test_workflow_non_determinism_detection():
    """If workflow code changes its mind about what to schedule, it raises ValueError."""
    def test_workflow(ctx: WorkflowContext) -> None:
        ctx.activity("Act2", {"v": 1}) # History says Act1!

    wf_def = WorkflowDefinition(name="test_wf", version="1", fn=test_workflow)
    ex_id = uuid.uuid4()

    view = WorkflowStateView(ex_id, "test_wf", "1", None, [
        ActivityState("Act1", {"v": 1}, "SCHEDULED", scheduled_seq=2)
    ], [], [], [], [], [])
    
    with pytest.raises(ValueError, match="Non-determinism detected"):
        WorkflowRunner.evaluate(wf_def, view)


def test_workflow_implicit_completion():
    """If a workflow returns without raising SuspendExecution, it's considered implicitly completed."""
    def test_workflow(ctx: WorkflowContext) -> None:
        pass # returns normally

    wf_def = WorkflowDefinition(name="test_wf", version="1", fn=test_workflow)
    ex_id = uuid.uuid4()

    view = WorkflowStateView(ex_id, "test_wf", "1", None, [], [], [], [], [], [])
    cmd = WorkflowRunner.evaluate(wf_def, view)
    assert isinstance(cmd, CompleteWorkflow)
    assert cmd.result is None
