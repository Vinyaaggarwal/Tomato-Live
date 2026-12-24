from typing import Callable

from fastapi import Depends, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database import get_db
from app.core.exceptions import AppError
from app.core.security import decode_access_token
from app.models.user import User, UserRole

bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    if credentials is None or not credentials.credentials:
        raise AppError("UNAUTHORIZED", "Authentication credentials were not provided", status.HTTP_401_UNAUTHORIZED)

    try:
        payload = decode_access_token(credentials.credentials)
    except ValueError:
        raise AppError("INVALID_TOKEN", "Invalid or expired authentication token", status.HTTP_401_UNAUTHORIZED)

    user_id = payload.get("sub")
    if not user_id:
        raise AppError("INVALID_TOKEN", "Token missing subject claim", status.HTTP_401_UNAUTHORIZED)

    stmt = (
        select(User)
        .options(
            selectinload(User.customer_profile),
            selectinload(User.restaurant_profile),
            selectinload(User.rider_profile),
        )
        .where(User.id == user_id)
    )
    result = await db.execute(stmt)
    user = result.scalar_one_or_none()
    if user is None or not user.is_active:
        raise AppError("UNAUTHORIZED", "User account not found or inactive", status.HTTP_401_UNAUTHORIZED)
    return user


def require_role(*allowed_roles: UserRole) -> Callable[..., User]:
    async def _role_checker(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed_roles:
            raise AppError(
                "FORBIDDEN",
                f"Role {current_user.role.value} is not permitted to access this resource",
                status.HTTP_403_FORBIDDEN,
            )
        return current_user

    return _role_checker
