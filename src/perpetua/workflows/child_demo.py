import logging
from perpetua.common.workflows import WorkflowContext, WorkflowDefinition, WORKFLOW_REGISTRY, ChildWorkflowFailed

log = logging.getLogger(__name__)

def simple_child_workflow(ctx: WorkflowContext) -> str:
    name = ctx.input.get("name", "World")
    return f"Hello, {name}!"

def failing_child_workflow(ctx: WorkflowContext) -> str:
    ctx.fail("This child is destined to fail")
    return ""

def looping_child_workflow(ctx: WorkflowContext) -> str:
    # Just sleeps in a loop to be cancellable
    from datetime import datetime, timezone
    for i in range(10):
        ctx.sleep_until(datetime(2030, 1, 1, tzinfo=timezone.utc))
    return "Done looping"

def parent_workflow(ctx: WorkflowContext) -> dict:
    # Start simple child
    result1 = ctx.child_workflow("simple_child_workflow", {"name": "Child1"})
    
    # Start failing child and catch exception
    error2 = None
    try:
        ctx.child_workflow("failing_child_workflow", {})
    except ChildWorkflowFailed as e:
        error2 = str(e)
        
    return {
        "result1": result1,
        "error2": error2,
    }

WORKFLOW_REGISTRY.register(WorkflowDefinition("simple_child_workflow", simple_child_workflow))
WORKFLOW_REGISTRY.register(WorkflowDefinition("failing_child_workflow", failing_child_workflow))
WORKFLOW_REGISTRY.register(WorkflowDefinition("looping_child_workflow", looping_child_workflow))
WORKFLOW_REGISTRY.register(WorkflowDefinition("parent_workflow", parent_workflow))
