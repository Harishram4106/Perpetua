#!/bin/bash
set -e

# Zero-downtime rolling update test — REQUIRES a live Kubernetes cluster
# with the perpetua deployments installed (k8s/base/).
#
# Spawns workflows continuously while rolling-restarting the API,
# orchestrator, and worker deployments, then asserts that no request
# failed and no workflow was lost. Workers drain gracefully on SIGTERM
# (finish the current task, then exit), so a rollout should not strand
# leases.
#
# Usage:
#   API_URL=https://api.example.com JWT_TOKEN=<admin JWT> ./scripts/test_rolling_update.sh

NAMESPACE=${NAMESPACE:-"perpetua"}
API_URL=${API_URL:?set API_URL to the deployed API base URL}
JWT_TOKEN=${JWT_TOKEN:?set JWT_TOKEN to an admin JWT}

STARTED_FILE=$(mktemp)
FAILED_FILE=$(mktemp)

spawn_workflow() {
    RESP=$(curl -s -w "\n%{http_code}" -X POST "$API_URL/workflows/start" \
        -H "Authorization: Bearer $JWT_TOKEN" \
        -H "Content-Type: application/json" \
        -d '{"workflow_type":"order_demo","input":{"source":"rolling-update-test"}}')
    CODE=$(echo "$RESP" | tail -1)
    if [ "$CODE" = "201" ]; then
        echo "$RESP" | head -1 | python3 -c "import sys,json;print(json.load(sys.stdin)['id'])" >> "$STARTED_FILE"
    else
        echo "$CODE" >> "$FAILED_FILE"
    fi
}

echo "Spawning continuous background traffic..."
(
    while true; do
        spawn_workflow
        sleep 0.2
    done
) &
TRAFFIC_PID=$!
trap 'kill $TRAFFIC_PID 2>/dev/null' EXIT

echo "Performing rolling restart of API, orchestrator, and worker..."
for D in perpetua-api perpetua-orchestrator perpetua-worker; do
    kubectl rollout restart deployment "$D" -n "$NAMESPACE"
    kubectl rollout status deployment "$D" -n "$NAMESPACE" --timeout=180s
done

kill $TRAFFIC_PID 2>/dev/null
trap - EXIT

STARTED=$(wc -l < "$STARTED_FILE" | tr -d ' ')
FAILED=$(wc -l < "$FAILED_FILE" | tr -d ' ')
echo "Traffic during rollout: $STARTED started, $FAILED failed requests"

if [ "$FAILED" != "0" ]; then
    echo "Test FAILED: $FAILED workflow-start requests failed during the rollout."
    exit 1
fi

echo "Waiting for started workflows to complete..."
sleep 20
INCOMPLETE=0
while read -r EX; do
    STATUS=$(curl -s "$API_URL/executions/$EX" -H "Authorization: Bearer $JWT_TOKEN" \
        | python3 -c "import sys,json;print(json.load(sys.stdin)['status'])")
    if [ "$STATUS" != "COMPLETED" ]; then
        echo "  $EX is $STATUS"
        INCOMPLETE=$((INCOMPLETE + 1))
    fi
done < "$STARTED_FILE"

if [ "$INCOMPLETE" != "0" ]; then
    echo "Test FAILED: $INCOMPLETE workflows did not complete after the rollout."
    exit 1
fi

echo "Test PASSED: zero failed requests and all $STARTED workflows completed across the rollout."
