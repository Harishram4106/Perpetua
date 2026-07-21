from datetime import datetime, timezone
from perpetua.common.workflows import WorkflowDefinition, WorkflowContext

def run_timer_signal_demo(ctx: WorkflowContext) -> dict:
    """
    A workflow that waits for a timer, then waits for a signal.
    Demonstrates durable waiting semantics.
    """
    
    # 1. Wait until a fixed date (test fast-forwards it)
    fire_at = datetime(2030, 1, 1, tzinfo=timezone.utc)
    ctx.sleep_until(fire_at)
    
    # 2. Perform some activity
    result = ctx.activity("EchoActivity", {"msg": "hello"})
    
    # 3. Wait for approval signal
    signal_payload = ctx.wait_for_signal("approval")
    
    ret = {
        "status": "done",
        "echo_result": result,
        "approval_info": signal_payload
    }
    print("\nWORKFLOW RETURNING:", ret)
    return ret

def validate_input(input_data: dict) -> None:
    pass

from perpetua.common.workflows import WORKFLOW_REGISTRY

TimerSignalDemo = WorkflowDefinition(
    name="timer_signal_demo",
    version="1",
    fn=run_timer_signal_demo,
    input_validator=validate_input
)

WORKFLOW_REGISTRY.register(TimerSignalDemo)
