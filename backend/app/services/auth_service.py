from fastapi import status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.core.security import create_access_token, hash_password, verify_password
from app.models.restaurant import MenuItem, Restaurant
from app.models.rider import Rider
from app.models.user import Customer, User, UserRole
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse, UserResponse


def build_user_response(user: User) -> UserResponse:
    return UserResponse(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        phone=user.phone,
        role=user.role,
        is_active=user.is_active,
        customer_id=user.customer_profile.id if user.customer_profile else None,
        restaurant_id=user.restaurant_profile.id if user.restaurant_profile else None,
        rider_id=user.rider_profile.id if user.rider_profile else None,
    )


def build_token_for_user(user: User) -> str:
    actor_id = None
    if user.customer_profile:
        actor_id = user.customer_profile.id
    elif user.restaurant_profile:
        actor_id = user.restaurant_profile.id
    elif user.rider_profile:
        actor_id = user.rider_profile.id

    extra = {"actor_id": actor_id} if actor_id else None
    return create_access_token(subject=user.id, role=user.role.value, extra_claims=extra)


async def register_user(db: AsyncSession, payload: RegisterRequest) -> TokenResponse:
    settings = get_settings()
    if payload.role == UserRole.ADMIN and not (settings.EVAL_MODE or settings.ENVIRONMENT == "development"):
        raise AppError(
            "ADMIN_REGISTRATION_DISABLED",
            "Self-registration as ADMIN is disabled outside development/evaluation mode",
            status.HTTP_403_FORBIDDEN,
        )

    existing = await db.execute(select(User).where(User.email == payload.email.lower()))
    if existing.scalar_one_or_none() is not None:
        raise AppError("EMAIL_ALREADY_EXISTS", "An account with this email already exists", status.HTTP_409_CONFLICT)

    user = User(
        email=payload.email.lower(),
        password_hash=hash_password(payload.password),
        full_name=payload.full_name,
        phone=payload.phone,
        role=payload.role,
        is_active=True,
    )
    db.add(user)
    await db.flush()

    if payload.role == UserRole.CUSTOMER:
        customer = Customer(
            user_id=user.id,
            default_lat=payload.lat,
            default_lng=payload.lng,
        )
        db.add(customer)
        await db.flush()
        user.customer_profile = customer
    elif payload.role == UserRole.RESTAURANT:
        restaurant = Restaurant(
            owner_user_id=user.id,
            name=payload.restaurant_name or f"{payload.full_name}'s Kitchen",
            address=payload.restaurant_address or "Connaught Place, New Delhi",
            lat=payload.lat if payload.lat is not None else 28.6139,
            lng=payload.lng if payload.lng is not None else 77.2090,
        )
        db.add(restaurant)
        await db.flush()
        default_item = MenuItem(
            restaurant_id=restaurant.id,
            name="Signature Tomato Bowl",
            description="Freshly prepared signature dish",
            category="Mains",
            price_cents=25000,
            is_available=True,
        )
        db.add(default_item)
        user.restaurant_profile = restaurant
    elif payload.role == UserRole.RIDER:
        rider = Rider(
            user_id=user.id,
            vehicle_type=payload.vehicle_type,
            capacity=payload.capacity,
            active_assignments_count=0,
            is_online=False,
        )
        db.add(rider)
        await db.flush()
        user.rider_profile = rider

    await db.commit()

    # Reload with relationships cleanly
    stmt = (
        select(User)
        .options(
            selectinload(User.customer_profile),
            selectinload(User.restaurant_profile),
            selectinload(User.rider_profile),
        )
        .where(User.id == user.id)
    )
    user = (await db.execute(stmt)).scalar_one()
    token = build_token_for_user(user)
    return TokenResponse(access_token=token, user=build_user_response(user))


async def authenticate_user(db: AsyncSession, payload: LoginRequest) -> TokenResponse:
    stmt = (
        select(User)
        .options(
            selectinload(User.customer_profile),
            selectinload(User.restaurant_profile),
            selectinload(User.rider_profile),
        )
        .where(User.email == payload.email.lower())
    )
    user = (await db.execute(stmt)).scalar_one_or_none()
    if user is None or not verify_password(payload.password, user.password_hash):
        raise AppError("INVALID_CREDENTIALS", "Invalid email or password", status.HTTP_401_UNAUTHORIZED)
    if not user.is_active:
        raise AppError("ACCOUNT_DISABLED", "This account has been disabled", status.HTTP_403_FORBIDDEN)

    token = build_token_for_user(user)
    return TokenResponse(access_token=token, user=build_user_response(user))
