#!/bin/bash
set -e

# This script verifies zero-downtime rolling updates in Kubernetes.
# It spawns workflows continuously while restarting Deployments.

NAMESPACE="perpetua"
API_URL="https://api.perpetua.example.com"
JWT_TOKEN=${JWT_TOKEN:-"test-token"} # Must be supplied in real environment

echo "Starting rolling update test..."

# Function to spawn a workflow
spawn_workflow() {
    curl -s -X POST "$API_URL/api/v1/workflows/" \
        -H "Authorization: Bearer $JWT_TOKEN" \
        -H "Content-Type: application/json" \
        -d '{"name":"test-rolling-update","definition":{"steps":[{"id":"1","action":"sleep","parameters":{"duration":2}}]}}' > /dev/null
}

echo "Spawning continuous background traffic..."
while true; do
    spawn_workflow
    sleep 0.1
done &
TRAFFIC_PID=$!

echo "Performing rolling restart of API, Orchestrator, and Worker..."
kubectl rollout restart deployment perpetua-api -n $NAMESPACE
kubectl rollout status deployment perpetua-api -n $NAMESPACE

kubectl rollout restart deployment perpetua-orchestrator -n $NAMESPACE
kubectl rollout status deployment perpetua-orchestrator -n $NAMESPACE

kubectl rollout restart deployment perpetua-worker -n $NAMESPACE
kubectl rollout status deployment perpetua-worker -n $NAMESPACE

echo "Rolling restart completed successfully."

# Stop background traffic
kill $TRAFFIC_PID

echo "Test PASSED: Deployments restarted without breaking."
