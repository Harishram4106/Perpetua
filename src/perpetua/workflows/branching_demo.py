from typing import Any
from perpetua.common.workflows import WorkflowContext, WorkflowDefinition, WORKFLOW_REGISTRY

def validate_branching_input(input_data: Any) -> Any:
    if not isinstance(input_data, dict):
        raise ValueError("Input must be a dictionary")
    if "item_id" not in input_data:
        raise ValueError("Missing 'item_id'")
    return input_data

def branching_demo_fn(ctx: WorkflowContext) -> None:
    # 1. Schedule a check activity and wait for its result
    inventory_result = ctx.activity("CheckInventory", ctx.input)

    # 2. Make a deterministic branch based on the result
    if inventory_result.get("in_stock"):
        # 3. Schedule another activity and wait for its result
        charge_result = ctx.activity("ChargeActivity", {"amount": inventory_result.get("price", 0)})
        ctx.complete({"status": "success", "charge": charge_result})
    else:
        # Or fail the workflow
        ctx.fail("Item is out of stock")


branching_demo = WorkflowDefinition(
    name="branching_demo",
    version="1",
    fn=branching_demo_fn,
    input_validator=validate_branching_input
)

WORKFLOW_REGISTRY.register(branching_demo)
