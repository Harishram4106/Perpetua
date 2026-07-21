from perpetua.common.workflows import WORKFLOW_REGISTRY, WorkflowDefinition, WorkflowContext

def patch_demo_workflow(ctx: WorkflowContext) -> dict:
    amount = ctx.input.get("amount", 0)
    
    # Run the charge
    charge_res = ctx.activity("charge_card", {"amount": amount})
    
    # Evaluate patch
    if ctx.patch("add-fraud-check"):
        ctx.activity("check_fraud", {"amount": amount, "charge_res": charge_res})
        
    return {"done": True}

WORKFLOW_REGISTRY.register(WorkflowDefinition(
    name="patch_demo",
    version="1",
    fn=patch_demo_workflow
))
