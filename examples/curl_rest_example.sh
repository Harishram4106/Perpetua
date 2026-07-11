curl -X POST https://api.perpetua.dev/v1/workflows \
  -H "Authorization: Bearer <YOUR_API_KEY>" \
  -H "Content-Type: application/json" \
  -d '{"workflow_type": "billing_workflow", "input": {"customer_id": "123"}}'
