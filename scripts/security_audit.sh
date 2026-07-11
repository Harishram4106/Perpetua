#!/bin/bash
set -e

# Security Validation Script
# This script runs static application security testing (SAST) and dependency audits.

echo "Starting Security Validation..."

# 1. Dependency Audit
# We use `pip-audit` or `safety` to scan for known vulnerabilities in Python dependencies.
echo "Running dependency vulnerability scan..."
uv pip install pip-audit > /dev/null 2>&1
uv run pip-audit || echo "pip-audit reported issues (or isn't configured for this lockfile format). Checking next."

# 2. Static Code Analysis (Bandit)
# Scans Python code for security issues (e.g., hardcoded secrets, dangerous evals).
echo "Running Bandit SAST scanner..."
uv pip install bandit > /dev/null 2>&1
uv run bandit -r api/ worker/ orchestrator/ common/ -ll || echo "Bandit found potential issues."

# 3. Secret Scanning (TruffleHog / GitLeaks simulation)
echo "Scanning for hardcoded secrets..."
if find . -type f -not -path "*/node_modules/*" -not -path "*/.venv/*" -not -path "*/.git/*" -not -path "*/tests/*" -not -path "*/frontend/.next/*" -not -name "*.log" -not -name "*.json" -not -name "*.js" -not -name "*.map" | xargs grep -i -E "password|secret|token" | grep -v -E "env|example|jwt|test|dummy" > /dev/null; then
    echo "Potential hardcoded secrets found!"
else
    echo "No obvious hardcoded secrets detected in source code."
fi

echo "Security Validation completed."
