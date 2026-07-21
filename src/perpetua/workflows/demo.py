from perpetua.common.workflows import WorkflowContext, WorkflowDefinition, WORKFLOW_REGISTRY

def order_demo_fn(ctx: WorkflowContext) -> None:
    ctx.activity("EchoActivity", ctx.input)

def charge_demo_fn(ctx: WorkflowContext) -> None:
    ctx.activity("ChargeActivity", ctx.input)

order_demo_def = WorkflowDefinition(
    name="order_demo",
    fn=order_demo_fn,
    version="1"
)

charge_demo_def = WorkflowDefinition(
    name="charge_demo",
    fn=charge_demo_fn,
    version="1"
)

if ("order_demo", "1") not in WORKFLOW_REGISTRY._workflows:
    WORKFLOW_REGISTRY.register(order_demo_def)
if ("charge_demo", "1") not in WORKFLOW_REGISTRY._workflows:
    WORKFLOW_REGISTRY.register(charge_demo_def)
