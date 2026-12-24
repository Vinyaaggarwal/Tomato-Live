from pydantic import BaseModel, Field


class NearLocation(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)


class EvalActorsRequest(BaseModel):
    riders: int = Field(default=10, ge=0, le=500)
    restaurants: int = Field(default=5, ge=0, le=100)
    customers: int = Field(default=20, ge=0, le=1000)
    near: NearLocation = Field(default_factory=lambda: NearLocation(lat=28.61, lng=77.21))
    rider_capacity: int = Field(default=2, ge=1, le=10)


class EvalRiderOut(BaseModel):
    id: str
    token: str
    capacity: int


class EvalActorOut(BaseModel):
    id: str
    token: str


class EvalActorsResponse(BaseModel):
    riders: list[EvalRiderOut]
    restaurants: list[EvalActorOut]
    customers: list[EvalActorOut]
