import secrets
import hashlib
from typing import List
from fastapi import APIRouter, HTTPException, Security
from pydantic import BaseModel

from perpetua.common.db import get_session
from perpetua.common.models import OrganizationMember, APIKey
from perpetua.common.schemas import STANDARD_RESPONSES
from perpetua.api.auth import Principal, require_user

router = APIRouter(prefix="/api-keys", tags=["API Keys"])

class APIKeyCreate(BaseModel):
    organization_id: str
    name: str

class APIKeyCreateResponse(BaseModel):
    id: str
    name: str
    key: str # Only returned once!

class APIKeyResponse(BaseModel):
    id: str
    name: str
    created_at: str

@router.post(
    "", 
    response_model=APIKeyCreateResponse,
    summary="Create API Key",
    description="Creates a new API key for a tenant organization. Returns the secret key only once.",
    responses={**STANDARD_RESPONSES, 201: {"description": "API Key created"}},
    status_code=201
)
def create_api_key(req: APIKeyCreate, principal: Principal = Security(require_user)):
    with get_session() as session:
        # Check permissions
        mem = session.query(OrganizationMember).filter(
            OrganizationMember.organization_id == req.organization_id,
            OrganizationMember.user_id == principal.subject
        ).first()
        
        if not mem or mem.role not in ["owner", "admin", "developer"]:
            raise HTTPException(status_code=403, detail="Not authorized to create API keys")
            
        # Generate raw key
        raw_secret = secrets.token_hex(32)
        raw_key = f"pt_{raw_secret}"
        
        # Hash it for storage
        key_hash = hashlib.sha256(raw_key.encode("utf-8")).hexdigest()
        
        new_key = APIKey(
            organization_id=req.organization_id,
            name=req.name,
            key_hash=key_hash,
            scopes=["all"]
        )
        session.add(new_key)
        session.flush()
        
        return APIKeyCreateResponse(
            id=str(new_key.id),
            name=new_key.name,
            key=raw_key
        )


@router.get(
    "/{organization_id}", 
    response_model=List[APIKeyResponse],
    summary="List API Keys",
    description="Returns a list of all active API keys for the specified organization.",
    responses=STANDARD_RESPONSES
)
def list_api_keys(organization_id: str, principal: Principal = Security(require_user)):
    with get_session() as session:
        mem = session.query(OrganizationMember).filter(
            OrganizationMember.organization_id == organization_id,
            OrganizationMember.user_id == principal.subject
        ).first()
        
        if not mem:
            raise HTTPException(status_code=403, detail="Not authorized to view API keys")
            
        keys = session.query(APIKey).filter(APIKey.organization_id == organization_id).all()
        
        results = []
        for k in keys:
            results.append(APIKeyResponse(
                id=str(k.id),
                name=k.name,
                created_at=k.created_at.isoformat()
            ))
        return results

@router.delete(
    "/{organization_id}/{key_id}",
    summary="Revoke API Key",
    description="Revokes and deletes an API key. Rejects subsequent requests made with it.",
    responses=STANDARD_RESPONSES
)
def revoke_api_key(organization_id: str, key_id: str, principal: Principal = Security(require_user)):
    with get_session() as session:
        mem = session.query(OrganizationMember).filter(
            OrganizationMember.organization_id == organization_id,
            OrganizationMember.user_id == principal.subject
        ).first()
        
        if not mem or mem.role not in ["owner", "admin"]:
            raise HTTPException(status_code=403, detail="Not authorized to revoke API keys")
            
        key = session.query(APIKey).filter(
            APIKey.organization_id == organization_id,
            APIKey.id == key_id
        ).first()
        
        if not key:
            raise HTTPException(status_code=404, detail="API Key not found")
            
        session.delete(key)
        return {"status": "success"}
