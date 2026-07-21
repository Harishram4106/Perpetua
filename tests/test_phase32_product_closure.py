from fastapi.testclient import TestClient
from perpetua.api.main import app
from tests.conftest import TEST_ADMIN_HEADERS

def test_list_vs_detail_contract(start_execution, db_session):
    # Need an execution
    exec_id = start_execution("demo", {})
    
    c = TestClient(app, headers=TEST_ADMIN_HEADERS)
    
    # 1. List endpoint MUST remain lightweight
    list_res = c.get("/executions").json()
    assert len(list_res) == 1
    lightweight_exec = list_res[0]
    
    # Ensure no heavy diagnostic placeholders leaked in
    assert "health" not in lightweight_exec
    assert "derived_state" not in lightweight_exec
    assert "derived_reason" not in lightweight_exec
    
    # 2. Detail endpoint MUST have heavy diagnostics
    detail_res = c.get(f"/executions/{exec_id}").json()
    assert "diagnosis" in detail_res
    assert "derived_state" in detail_res
    pass

