# Troubleshooting

## Stuck Workflows
Check the `/executions/stuck` endpoint. This exposes advanced diagnostics.
Common reasons:
- `HEALTH_STUCK_ORPHANED_RETRY`: Max retries exceeded.
- `HEALTH_WAITING_ON_LEASE`: Worker crashed while holding lease. Wait for lease to expire or use force-expire API if worker is dead.
