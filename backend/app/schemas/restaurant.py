from pydantic import BaseModel, Field


class MenuItemCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = None
    category: str = Field(default="Mains", max_length=80)
    price_cents: int = Field(gt=0)
    is_available: bool = True
    image_url: str | None = None


class MenuItemUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    category: str | None = Field(default=None, max_length=80)
    price_cents: int | None = Field(default=None, gt=0)
    is_available: bool | None = None
    image_url: str | None = None


class MenuItemResponse(BaseModel):
    id: str
    restaurant_id: str
    name: str
    description: str | None
    category: str
    price_cents: int
    is_available: bool
    image_url: str | None

    model_config = {"from_attributes": True}


class RestaurantResponse(BaseModel):
    id: str
    owner_user_id: str
    name: str
    description: str | None
    cuisine: str
    address: str
    lat: float
    lng: float
    is_open: bool
    avg_prep_minutes: int

    model_config = {"from_attributes": True}


class RestaurantDetailResponse(RestaurantResponse):
    menu_items: list[MenuItemResponse] = []
