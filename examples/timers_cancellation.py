from perpetua_sdk import workflow
from datetime import timedelta

@workflow
def delayed_execution():
    try:
        yield workflow.sleep(timedelta(hours=24))
    except workflow.CancelledError:
        print("Workflow was cancelled while waiting.")
