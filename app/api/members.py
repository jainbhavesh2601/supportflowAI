import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit import record
from app.db import get_db
from app.models import Invitation, User
from app.schemas import (
    InvitationAccept,
    InvitationCreate,
    InvitationToken,
    MemberRoleUpdate,
    UserOut,
)
from app.security import current_user, password_hash

router = APIRouter(tags=["organization members"])


def administrator(user: User = Depends(current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Administrator permission required")
    return user


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


@router.post(
    "/organization/invitations", response_model=InvitationToken, status_code=status.HTTP_201_CREATED
)
def create_invitation(
    data: InvitationCreate,
    response: Response,
    user: User = Depends(administrator),
    db: Session = Depends(get_db),
):
    token = secrets.token_urlsafe(32)
    expires_at = datetime.now(UTC) + timedelta(hours=24)
    invitation = Invitation(
        organization_id=user.organization_id,
        created_by_id=user.id,
        email=data.email,
        role=data.role,
        token_hash=token_digest(token),
        expires_at=expires_at,
    )
    db.add(invitation)
    db.flush()
    record(db, user, "invitation.created", "invitation", invitation.id)
    db.commit()
    response.headers["Cache-Control"] = "no-store"
    return InvitationToken(token=token, expires_at=expires_at)


@router.post("/invitations/accept", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def accept_invitation(data: InvitationAccept, db: Session = Depends(get_db)):
    password_digest = password_hash.hash(data.password)
    now = datetime.now(UTC)
    invitation = db.execute(
        update(Invitation)
        .where(
            Invitation.token_hash == token_digest(data.token),
            Invitation.consumed_at.is_(None),
            Invitation.expires_at > now,
        )
        .values(consumed_at=now)
        .returning(Invitation.organization_id, Invitation.email, Invitation.role)
    ).first()
    if invitation is None:
        raise HTTPException(
            status_code=400, detail="Invitation is invalid, expired, or already used"
        )
    user = User(
        organization_id=invitation.organization_id,
        email=invitation.email,
        role=invitation.role,
        password_hash=password_digest,
    )
    db.add(user)
    try:
        db.flush()
        record(db, user, "invitation.accepted", "user", user.id)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Unable to create account") from None
    db.refresh(user)
    return user


@router.get("/organization/members", response_model=list[UserOut])
def list_members(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(administrator),
    db: Session = Depends(get_db),
):
    return db.scalars(
        select(User)
        .where(User.organization_id == user.organization_id)
        .order_by(User.email.asc(), User.id.asc())
        .offset(offset)
        .limit(limit)
    ).all()


@router.patch("/organization/members/{member_id}", response_model=UserOut)
def change_role(
    member_id: str,
    data: MemberRoleUpdate,
    user: User = Depends(administrator),
    db: Session = Depends(get_db),
):
    member = db.scalar(
        select(User).where(User.id == member_id, User.organization_id == user.organization_id)
    )
    if member is None:
        raise HTTPException(status_code=404, detail="Member not found")
    if member.role == "admin":
        raise HTTPException(status_code=403, detail="Administrator role cannot be changed")
    member.role = data.role
    record(db, user, "member.role_changed", "user", member.id)
    db.commit()
    db.refresh(member)
    return member
