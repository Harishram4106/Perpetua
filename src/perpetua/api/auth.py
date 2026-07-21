"""
API authentication and authorization for Perpetua.

Auth mechanism: JWT Bearer token
  - PERPETUA_JWT_SECRET must be set via environment variable.

Usage (in route handlers):
    from perpetua.api.auth import require_user, require_admin, Principal
    @app.get("/executions", ...)
    def list_executions(principal: Principal = Security(require_user)):
        ...

The returned Principal carries:
    principal.subject: str
    principal.role: str       — "user" or "admin"
    principal.tenant_id: str | None
"""
from __future__ import annotations

import os
import jwt
from dataclasses import dataclass

from fastapi import HTTPException, Security, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

_bearer = HTTPBearer(auto_error=False)

# ── Key loading ───────────────────────────────────────────────────────────────

_MIN_KEY_LENGTH = 16  # bytes represented as hex/random string

def _get_jwt_secret() -> str:
    val = os.environ.get("PERPETUA_JWT_SECRET", "")
    if not val:
        raise RuntimeError(
            "[Perpetua] Required environment variable 'PERPETUA_JWT_SECRET' is not set. "
            "Set it to a secret token of at least 16 characters before starting the server."
        )
    if len(val) < _MIN_KEY_LENGTH:
        raise RuntimeError(
            f"[Perpetua] 'PERPETUA_JWT_SECRET' is too short (got {len(val)} chars, need {_MIN_KEY_LENGTH}+). "
            "Use a cryptographically random token."
        )
    return val

# ── Principal ─────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Principal:
    subject: str
    role: str       # "user" | "admin"
    tenant_id: str | None = None

    # for backwards compatibility with tests that expected 'identity'
    @property
    def identity(self) -> str:
        return self.subject

# ── Core verification ─────────────────────────────────────────────────────────

def _verify_token(token: str | None) -> Principal | None:
    """
    Returns a Principal if the token is a valid JWT or API Key.
    """
    if not token:
        return None
        
    if token.startswith("pt_"):
        # API Key authentication
        import hashlib
        from perpetua.common.db import SessionLocal
        from perpetua.common.models import APIKey
        
        key_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        
        with SessionLocal() as session:
            api_key = session.query(APIKey).filter(APIKey.key_hash == key_hash).first()
            if not api_key:
                return None
            return Principal(subject=f"api_key:{api_key.id}", role="developer", tenant_id=api_key.organization_id)

    # JWT authentication
    try:
        secret = _get_jwt_secret()
    except RuntimeError:
        # Config error — fail closed
        return None

    try:
        # PyJWT verifies 'exp' automatically if present. 
        # Adding options to be explicit.
        payload = jwt.decode(token, secret, algorithms=["HS256"], options={"verify_exp": True})
    except jwt.InvalidTokenError:
        return None
    
    sub = payload.get("sub")
    role = payload.get("role")
    tenant_id = payload.get("tenant_id")
    
    if not sub or not role:
        return None
        
    return Principal(subject=sub, role=role, tenant_id=tenant_id)


# ── FastAPI dependencies ───────────────────────────────────────────────────────

def _extract_token(credentials: HTTPAuthorizationCredentials | None) -> str | None:
    if credentials is None:
        return None
    if credentials.scheme.lower() != "bearer":
        return None
    return credentials.credentials


from fastapi import Request

def require_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Security(_bearer),
) -> Principal:
    """
    Dependency: caller must present a valid user or admin API key.
    Returns the authenticated Principal.
    Raises 401 if no/invalid token, 403 if token valid but wrong role.
    """
    token = _extract_token(credentials)
    principal = _verify_token(token)
    if principal is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid JWT token. Provide a Bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
        
    tenant_id = request.headers.get("x-tenant-id")
    if tenant_id and not principal.subject.startswith("api_key:"):
        from perpetua.common.db import SessionLocal
        from perpetua.common.models import OrganizationMember
        with SessionLocal() as session:
            member = session.query(OrganizationMember).filter(
                OrganizationMember.user_id == principal.subject,
                OrganizationMember.organization_id == tenant_id
            ).first()
            if not member:
                raise HTTPException(status_code=403, detail="Not a member of the requested tenant")
            principal = Principal(
                subject=principal.subject,
                role=member.role,
                tenant_id=tenant_id
            )
            
    return principal


def require_admin(
    credentials: HTTPAuthorizationCredentials | None = Security(_bearer),
) -> Principal:
    """
    Dependency: caller must present a valid admin API key.
    Returns the authenticated Principal.
    Raises 401 if no/invalid token, 403 if user-only token is provided.
    """
    token = _extract_token(credentials)
    principal = _verify_token(token)
    if principal is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid JWT token. Provide a Bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if principal.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin role required for this endpoint.",
        )
    return principal
