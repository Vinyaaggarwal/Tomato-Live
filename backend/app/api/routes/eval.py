import random
import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_db
from app.core.exceptions import AppError
from app.core.security import create_access_token, hash_password
from app.models.restaurant import MenuItem, Restaurant
from app.models.rider import Rider
from app.models.user import Customer, User, UserRole
from app.schemas.eval import EvalActorOut, EvalActorsRequest, EvalActorsResponse, EvalRiderOut

router = APIRouter(prefix="/api/eval", tags=["Evaluation"])


@router.post("/actors", response_model=EvalActorsResponse, status_code=status.HTTP_201_CREATED)
async def generate_eval_actors(
    payload: EvalActorsRequest,
    db: AsyncSession = Depends(get_db),
) -> EvalActorsResponse:
    settings = get_settings()
    if not settings.EVAL_MODE:
        raise AppError("EVAL_MODE_DISABLED", "Evaluation mode is disabled", status.HTTP_403_FORBIDDEN)

    batch_tag = uuid.uuid4().hex[:8]
    default_pw_hash = hash_password("eval-pass-123")

    riders_out: list[EvalRiderOut] = []
    restaurants_out: list[EvalActorOut] = []
    customers_out: list[EvalActorOut] = []

    for i in range(payload.riders):
        user = User(
            email=f"eval_rider_{batch_tag}_{i}@tomato.live",
            password_hash=default_pw_hash,
            full_name=f"Eval Rider {i + 1}",
            role=UserRole.RIDER,
            is_active=True,
        )
        db.add(user)
        await db.flush()
        rider = Rider(
            user_id=user.id,
            vehicle_type="bike",
            capacity=payload.rider_capacity,
            active_assignments_count=0,
            is_online=False,
        )
        db.add(rider)
        await db.flush()
        token = create_access_token(
            subject=user.id,
            role=UserRole.RIDER.value,
            extra_claims={"actor_id": rider.id},
        )
        riders_out.append(EvalRiderOut(id=rider.id, token=token, capacity=rider.capacity))

    for i in range(payload.restaurants):
        user = User(
            email=f"eval_rest_{batch_tag}_{i}@tomato.live",
            password_hash=default_pw_hash,
            full_name=f"Eval Kitchen {i + 1}",
            role=UserRole.RESTAURANT,
            is_active=True,
        )
        db.add(user)
        await db.flush()
        lat = payload.near.lat + random.uniform(-0.02, 0.02)
        lng = payload.near.lng + random.uniform(-0.02, 0.02)
        restaurant = Restaurant(
            owner_user_id=user.id,
            name=f"Tomato Kitchen #{i + 1}",
            cuisine="Indian & Fast Food",
            address=f"Sector {i + 1}, Central Zone",
            lat=lat,
            lng=lng,
            is_open=True,
        )
        db.add(restaurant)
        await db.flush()
        db.add(
            MenuItem(
                restaurant_id=restaurant.id,
                name="Eval Special Thali",
                category="Mains",
                price_cents=25000,
                is_available=True,
            )
        )
        token = create_access_token(
            subject=user.id,
            role=UserRole.RESTAURANT.value,
            extra_claims={"actor_id": restaurant.id},
        )
        restaurants_out.append(EvalActorOut(id=restaurant.id, token=token))

    for i in range(payload.customers):
        user = User(
            email=f"eval_cust_{batch_tag}_{i}@tomato.live",
            password_hash=default_pw_hash,
            full_name=f"Eval Customer {i + 1}",
            role=UserRole.CUSTOMER,
            is_active=True,
        )
        db.add(user)
        await db.flush()
        customer = Customer(
            user_id=user.id,
            default_address=f"Block {i + 1}, Metro Enclave",
            default_lat=payload.near.lat + random.uniform(-0.025, 0.025),
            default_lng=payload.near.lng + random.uniform(-0.025, 0.025),
        )
        db.add(customer)
        await db.flush()
        token = create_access_token(
            subject=user.id,
            role=UserRole.CUSTOMER.value,
            extra_claims={"actor_id": customer.id},
        )
        customers_out.append(EvalActorOut(id=customer.id, token=token))

    await db.commit()
    return EvalActorsResponse(
        riders=riders_out,
        restaurants=restaurants_out,
        customers=customers_out,
    )
