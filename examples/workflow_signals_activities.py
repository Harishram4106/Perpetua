from perpetua_sdk import workflow, activity

@activity
def charge_customer(customer_id: str, amount: float):
    return {"status": "success"}

@workflow
def order_fulfillment():
    # Wait for a signal to proceed
    signal = yield workflow.wait_for_signal("payment_approved")
    yield workflow.call_activity(charge_customer, customer_id="123", amount=50.0)
