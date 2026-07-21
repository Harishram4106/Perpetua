from typing import List
from fastapi import APIRouter, HTTPException, Security
from pydantic import BaseModel, EmailStr

from perpetua.common.db import get_session
from perpetua.common.models import Organization, OrganizationMember, User
from perpetua.common.schemas import STANDARD_RESPONSES
from perpetua.api.auth import Principal, require_user

router = APIRouter(prefix="/organizations", tags=["Organizations"])

class OrgCreate(BaseModel):
    id: str # The slug, e.g. "acme-corp"
    name: str

class OrgMemberResponse(BaseModel):
    user_id: str
    email: EmailStr
    role: str

class OrgResponse(BaseModel):
    id: str
    name: str
    role: str # role of the requesting user

class OrgDetailResponse(BaseModel):
    id: str
    name: str
    members: List[OrgMemberResponse]

class InviteMember(BaseModel):
    email: EmailStr
    role: str = "developer"


@router.post(
    "", 
    response_model=OrgResponse,
    summary="Create Organization",
    description="Creates a new organization and assigns the caller as the owner.",
    responses={**STANDARD_RESPONSES, 201: {"description": "Organization created"}},
    status_code=201
)
def create_organization(org_data: OrgCreate, principal: Principal = Security(require_user)):
    with get_session() as session:
        existing = session.query(Organization).filter(Organization.id == org_data.id).first()
        if existing:
            raise HTTPException(status_code=400, detail="Organization ID already taken")
            
        # Create Org
        org = Organization(id=org_data.id, name=org_data.name)
        session.add(org)
        session.flush()
        
        # Add creator as owner
        member = OrganizationMember(
            organization_id=org.id,
            user_id=principal.subject,
            role="owner"
        )
        session.add(member)
        
        return OrgResponse(id=org.id, name=org.name, role="owner")


@router.get(
    "", 
    response_model=List[OrgResponse],
    summary="List Organizations",
    description="Returns a list of organizations the caller is a member of.",
    responses=STANDARD_RESPONSES,
)
def list_organizations(principal: Principal = Security(require_user)):
    with get_session() as session:
        memberships = session.query(OrganizationMember).filter(OrganizationMember.user_id == principal.subject).all()
        
        results = []
        for mem in memberships:
            results.append(OrgResponse(
                id=mem.organization.id,
                name=mem.organization.name,
                role=mem.role
            ))
        return results


@router.get(
    "/{org_id}", 
    response_model=OrgDetailResponse,
    summary="Get Organization",
    description="Returns details for a specific organization, including member list.",
    responses=STANDARD_RESPONSES,
)
def get_organization(org_id: str, principal: Principal = Security(require_user)):
    with get_session() as session:
        mem = session.query(OrganizationMember).filter(
            OrganizationMember.organization_id == org_id,
            OrganizationMember.user_id == principal.subject
        ).first()
        
        if not mem:
            raise HTTPException(status_code=403, detail="Not a member of this organization")
            
        org = mem.organization
        member_responses = []
        for m in org.members:
            member_responses.append(OrgMemberResponse(
                user_id=str(m.user_id),
                email=m.user.email,
                role=m.role
            ))
            
        return OrgDetailResponse(id=org.id, name=org.name, members=member_responses)


@router.post(
    "/{org_id}/members",
    summary="Invite Member",
    description="Invites an existing user to the organization. Caller must be owner or admin.",
    responses=STANDARD_RESPONSES,
)
def invite_member(org_id: str, invite: InviteMember, principal: Principal = Security(require_user)):
    with get_session() as session:
        caller_mem = session.query(OrganizationMember).filter(
            OrganizationMember.organization_id == org_id,
            OrganizationMember.user_id == principal.subject
        ).first()
        
        if not caller_mem or caller_mem.role not in ["owner", "admin"]:
            raise HTTPException(status_code=403, detail="Not authorized to invite members")
            
        user = session.query(User).filter(User.email == invite.email).first()
        if not user:
            raise HTTPException(status_code=404, detail="User not found (must register first)")
            
        existing_mem = session.query(OrganizationMember).filter(
            OrganizationMember.organization_id == org_id,
            OrganizationMember.user_id == user.id
        ).first()
        
        if existing_mem:
            raise HTTPException(status_code=400, detail="User is already a member")
            
        new_mem = OrganizationMember(
            organization_id=org_id,
            user_id=user.id,
            role=invite.role
        )
        session.add(new_mem)
        return {"status": "success"}
