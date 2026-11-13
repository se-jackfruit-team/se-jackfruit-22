
import os
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from .database import get_db
from .models import User

SECRET_KEY = os.getenv("SECRET_KEY", "local-development-key-change-before-deployment")
ALGORITHM = "HS256"

# Use HTTP Bearer authentication for Swagger
oauth2 = HTTPBearer()


def issue_token(user: User) -> str:
    return jwt.encode(
        {
            "sub": str(user.id),
            "exp": datetime.now(timezone.utc) + timedelta(days=1)
        },
        SECRET_KEY,
        algorithm=ALGORITHM
    )


def current_user(
    credentials: HTTPAuthorizationCredentials = Depends(oauth2),
    db: Session = Depends(get_db)
) -> User:
    unauthorized = HTTPException(
        status_code=401,
        detail="Please sign in again",
        headers={"WWW-Authenticate": "Bearer"}
    )

    try:
        token = credentials.credentials
        user_id = int(jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        raise unauthorized

    user = db.get(User, user_id)

    if not user:
        raise unauthorized

    return user


def require_role(*roles: str):
    def check(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(
                status_code=403,
                detail="You do not have permission for this action"
            )
        return user

    return check
