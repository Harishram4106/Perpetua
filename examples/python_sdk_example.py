from perpetua_sdk import PerpetuaClient, Workflow

client = PerpetuaClient(token="<YOUR_API_KEY>")

@Workflow(name="billing_workflow")
def run_billing(customer_id: str):
    pass
