# Security

- **JWT Validation**: All endpoints except `/health` mandate valid JWT tokens.
- **Tenant Isolation**: Non-admin roles strictly query records scoped by `tenant_id`.
- **CORS**: Strictly enforced via `PERPETUA_CORS_ORIGINS`.
- **Secrets**: Never commit `.env` or hardcode `PERPETUA_JWT_SECRET`.
