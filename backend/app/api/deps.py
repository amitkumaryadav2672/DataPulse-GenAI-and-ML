import uuid

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import decode_access_token
from app.models.dataset import Dataset
from app.models.user import User

bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Authenticate request via Bearer JWT and return the active User."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials were not provided.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        payload = decode_access_token(credentials.credentials)
        user_id = uuid.UUID(str(payload.get("sub", "")))
        token_version = int(payload.get("tv", -1))
    except (jwt.PyJWTError, ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    user = db.get(User, user_id)
    if user is None or not user.is_active or user.token_version != token_version:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired or revoked. Please sign in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def get_owned_record(
    db: Session,
    model_cls: type,
    record_id: uuid.UUID,
    user_id: uuid.UUID,
    detail: str = "Resource not found.",
    dataset_id: uuid.UUID | None = None,
):
    """Fetch a model row only if it belongs to the specified user (and optional dataset)."""
    query = db.query(model_cls).filter(
        model_cls.id == record_id,
        model_cls.user_id == user_id,
    )
    if dataset_id is not None:
        query = query.filter(model_cls.dataset_id == dataset_id)
    record = query.first()
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=detail,
        )
    return record


def get_owned_dataset(
    dataset_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dataset:
    """Fetch a dataset only if it belongs to the authenticated user."""
    return get_owned_record(
        db=db,
        model_cls=Dataset,
        record_id=dataset_id,
        user_id=current_user.id,
        detail="Dataset not found.",
    )
