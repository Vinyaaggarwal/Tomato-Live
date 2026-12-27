from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.support_agent import ask_support
from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.database import get_db
from app.core.rate_limiter import enforce_rate_limit
from app.core.redis_client import get_redis
from app.models.user import User

router = APIRouter(prefix="/api/support", tags=["AI Support"])


class SupportAskRequest(BaseModel):
    order_id: str
    question: str = Field(min_length=1, max_length=1000)


class SupportAskResponse(BaseModel):
    order_id: str
    answer: str
    delay_reason: str
    tools_called: list[str]


@router.post("/ask", response_model=SupportAskResponse)
async def ask_support_endpoint(
    payload: SupportAskRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SupportAskResponse:
    settings = get_settings()
    actor_id = current_user.customer_profile.id if current_user.customer_profile else current_user.id
    await enforce_rate_limit("support_ask", actor_id, settings.RATE_LIMIT_SUPPORT_ASK_PER_MIN)
    redis = get_redis()
    result = await ask_support(db, redis, current_user, payload.order_id, payload.question)
    return SupportAskResponse(**result)
