from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import require_role
from app.core.database import get_db
from app.core.exceptions import AppError
from app.models.restaurant import MenuItem, Restaurant
from app.models.user import User, UserRole
from app.schemas.restaurant import (
    MenuItemCreate,
    MenuItemResponse,
    MenuItemUpdate,
    RestaurantDetailResponse,
    RestaurantResponse,
)

router = APIRouter(prefix="/api/restaurants", tags=["Restaurants"])


@router.get("", response_model=list[RestaurantResponse])
async def list_restaurants(db: AsyncSession = Depends(get_db)) -> list[Restaurant]:
    result = await db.execute(select(Restaurant).order_by(Restaurant.name))
    return list(result.scalars().all())


@router.get("/{restaurant_id}", response_model=RestaurantDetailResponse)
async def get_restaurant(restaurant_id: str, db: AsyncSession = Depends(get_db)) -> Restaurant:
    stmt = (
        select(Restaurant)
        .options(selectinload(Restaurant.menu_items))
        .where(Restaurant.id == restaurant_id)
    )
    restaurant = (await db.execute(stmt)).scalar_one_or_none()
    if restaurant is None:
        raise AppError("RESTAURANT_NOT_FOUND", "Restaurant not found", status.HTTP_404_NOT_FOUND)
    return restaurant


@router.post("/menu", response_model=MenuItemResponse, status_code=status.HTTP_201_CREATED)
async def create_menu_item(
    payload: MenuItemCreate,
    current_user: User = Depends(require_role(UserRole.RESTAURANT)),
    db: AsyncSession = Depends(get_db),
) -> MenuItem:
    if not current_user.restaurant_profile:
        raise AppError("RESTAURANT_NOT_FOUND", "Restaurant profile not found", status.HTTP_404_NOT_FOUND)

    item = MenuItem(
        restaurant_id=current_user.restaurant_profile.id,
        name=payload.name,
        description=payload.description,
        category=payload.category,
        price_cents=payload.price_cents,
        is_available=payload.is_available,
        image_url=payload.image_url,
    )
    db.add(item)
    await db.commit()
    await db.refresh(item)
    return item


@router.patch("/menu/{item_id}", response_model=MenuItemResponse)
async def update_menu_item(
    item_id: str,
    payload: MenuItemUpdate,
    current_user: User = Depends(require_role(UserRole.RESTAURANT)),
    db: AsyncSession = Depends(get_db),
) -> MenuItem:
    if not current_user.restaurant_profile:
        raise AppError("RESTAURANT_NOT_FOUND", "Restaurant profile not found", status.HTTP_404_NOT_FOUND)

    item = (await db.execute(select(MenuItem).where(MenuItem.id == item_id))).scalar_one_or_none()
    if item is None:
        raise AppError("MENU_ITEM_NOT_FOUND", "Menu item not found", status.HTTP_404_NOT_FOUND)
    if item.restaurant_id != current_user.restaurant_profile.id:
        raise AppError("FORBIDDEN", "You can only manage your own restaurant menu", status.HTTP_403_FORBIDDEN)

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(item, field, value)

    await db.commit()
    await db.refresh(item)
    return item
