from fastapi import APIRouter, Depends, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import FaceEmbedding, User
from app.schemas import MeOut, ProfileUpdate, UserOut
from app.security import get_current_user
from app.services.face import ModelUnavailable, get_face_service

router = APIRouter(prefix="/users", tags=["Users"])


def current_model_id() -> str | None:
    try:
        return get_face_service().model_id
    except ModelUnavailable:
        return None


def _me(db: Session, user: User) -> MeOut:
    has_face = db.scalar(
        select(FaceEmbedding.id)
        .where(FaceEmbedding.user_id == user.user_id, FaceEmbedding.model_id == current_model_id())
        .limit(1)
    )
    return MeOut(**UserOut.model_validate(user).model_dump(), has_face=has_face is not None)


@router.get("/me", response_model=MeOut)
def read_me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _me(db, user)


@router.patch("/me", response_model=MeOut)
def update_me(data: ProfileUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    for field, value in data.model_dump(exclude_none=True).items():
        setattr(user, field, value)
    db.commit()
    return _me(db, user)


@router.delete("/me/face", status_code=status.HTTP_204_NO_CONTENT)
def delete_my_face(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Delete all of the user's stored face data."""
    db.execute(delete(FaceEmbedding).where(FaceEmbedding.user_id == user.user_id))
    db.commit()
