from datetime import timedelta, datetime, timezone
import jwt
from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, EmailStr
import passlib.hash

from perpetua.common.db import get_session
from perpetua.common.models import User
from perpetua.common.schemas import STANDARD_RESPONSES
from perpetua.api.auth import _get_jwt_secret

router = APIRouter(prefix="/auth", tags=["Auth"])

class UserRegister(BaseModel):
    email: EmailStr
    password: str

class UserLogin(BaseModel):
    email: EmailStr
    password: str

class UserProfile(BaseModel):
    id: str
    email: EmailStr

class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "Bearer"

def create_access_token(user_id: str, email: str) -> str:
    # Use the same secret for both user tokens and API validation
    secret = _get_jwt_secret()
    payload = {
        "sub": user_id,
        "email": email,
        "role": "user",
        # In a real SaaS, a user can have multiple organizations, but for now we put tenant_id as None
        # They will select their org context in subsequent requests or the token can include their orgs.
        "exp": datetime.now(timezone.utc) + timedelta(hours=24)
    }
    return jwt.encode(payload, secret, algorithm="HS256")


@router.post(
    "/register", 
    response_model=TokenResponse,
    summary="Register User",
    description="Registers a new user and returns a JWT access token.",
    responses={**STANDARD_RESPONSES, 201: {"description": "User created"}},
    status_code=201
)
def register(user_data: UserRegister):
    with get_session() as session:
        # Check if user exists
        existing = session.query(User).filter(User.email == user_data.email).first()
        if existing:
            raise HTTPException(status_code=400, detail="Email already registered")
        
        # Hash password
        hashed = passlib.hash.argon2.hash(user_data.password)
        
        # Create user
        new_user = User(email=user_data.email, password_hash=hashed, is_verified=1)
        session.add(new_user)
        session.flush() # flush to get the user id
        
        token = create_access_token(str(new_user.id), str(new_user.email))
        return TokenResponse(access_token=token)


@router.post(
    "/login", 
    response_model=TokenResponse,
    summary="Login User",
    description="Authenticates a user and returns a JWT access token.",
    responses=STANDARD_RESPONSES
)
def login(user_data: UserLogin):
    with get_session() as session:
        user = session.query(User).filter(User.email == user_data.email).first()
        if not user or not passlib.hash.argon2.verify(user_data.password, str(user.password_hash)):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid credentials",
            )
            
        token = create_access_token(str(user.id), str(user.email))
        return TokenResponse(access_token=token)

from fastapi import Security
from perpetua.api.auth import Principal, require_user

@router.get(
    "/verify", 
    response_model=UserProfile,
    summary="Verify Token",
    description="Verifies the current JWT access token and returns the user profile.",
    responses=STANDARD_RESPONSES
)
def verify_token(principal: Principal = Security(require_user)):
    with get_session() as session:
        user = session.query(User).filter(User.id == principal.subject).first()
        if not user:
            raise HTTPException(status_code=404, detail="User not found")
        return UserProfile(id=str(user.id), email=user.email)
