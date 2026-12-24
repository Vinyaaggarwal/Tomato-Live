from datetime import datetime
from pydantic import BaseModel, Field


class LocationUpdateRequest(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)


class LocationUpdateResponse(BaseModel):
    rider_id: str
    lat: float
    lng: float
    is_online: bool
    last_seen_at: int


class OfferOut(BaseModel):
    offer_id: str
    order_id: str
    restaurant_id: str | None = None
    restaurant_name: str | None = None
    restaurant_lat: float | None = None
    restaurant_lng: float | None = None
    delivery_address: str | None = None
    delivery_lat: float | None = None
    delivery_lng: float | None = None
    expires_at: datetime | None = None
    status: str = "PENDING"


class OffersListResponse(BaseModel):
    offers: list[OfferOut]


class OfferAcceptResponse(BaseModel):
    offer_id: str
    order_id: str
    rider_id: str
    assignment_id: str
    status: str


class RiderProfileResponse(BaseModel):
    id: str
    user_id: str
    vehicle_type: str
    capacity: int
    active_assignments_count: int
    is_online: bool
    last_lat: float | None
    last_lng: float | None
    last_seen_at: datetime | None
