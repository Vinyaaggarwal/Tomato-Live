from datetime import datetime
from pydantic import BaseModel, Field

from app.models.order import OrderStatus


class OrderItemInput(BaseModel):
    menu_item_id: str
    quantity: int = Field(ge=1, le=50)


class OrderCreateRequest(BaseModel):
    restaurant_id: str
    items: list[OrderItemInput] = Field(min_length=1)
    delivery_address: str = Field(default="Connaught Place, New Delhi", min_length=1, max_length=500)
    delivery_lat: float = Field(default=28.6139, ge=-90, le=90)
    delivery_lng: float = Field(default=77.2090, ge=-180, le=180)
    notes: str | None = Field(default=None, max_length=500)


class OrderStatusUpdateRequest(BaseModel):
    status: OrderStatus
    reason: str | None = Field(default=None, max_length=500)


class OrderItemResponse(BaseModel):
    id: str
    menu_item_id: str
    name_snapshot: str
    unit_price_cents: int
    quantity: int

    model_config = {"from_attributes": True}


class OrderStatusHistoryResponse(BaseModel):
    id: str
    from_status: OrderStatus | None
    to_status: OrderStatus
    reason: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


class OrderResponse(BaseModel):
    id: str
    customer_id: str
    restaurant_id: str
    assigned_rider_id: str | None
    status: OrderStatus
    payment_status: str
    total: float
    total_cents: int
    delivery_address: str
    delivery_lat: float
    delivery_lng: float
    notes: str | None
    created_at: datetime
    updated_at: datetime
    ready_at: datetime | None = None
    picked_up_at: datetime | None = None
    delivered_at: datetime | None = None
    cancelled_at: datetime | None = None
    items: list[OrderItemResponse] = []
    status_history: list[OrderStatusHistoryResponse] = []
