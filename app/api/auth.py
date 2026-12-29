from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Organization, User
from app.schemas import Login, Register, Token, UserOut
from app.security import create_token, dummy_password_hash, password_hash

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register(data: Register, db: Session = Depends(get_db)):
    org = Organization(name=data.organization)
    db.add(org)
    db.flush()
    user = User(
        organization_id=org.id, email=data.email, password_hash=password_hash.hash(data.password)
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Unable to register account") from None
    db.refresh(user)
    return user


@router.post("/login", response_model=Token)
def login(data: Login, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == data.email.lower()))
    verified = password_hash.verify(
        data.password, user.password_hash if user else dummy_password_hash
    )
    if user is None or not verified:
        raise HTTPException(status_code=401, detail="Invalid email or password")
    return Token(access_token=create_token(user.id))
