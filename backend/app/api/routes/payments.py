from fastapi import APIRouter, Depends, Header, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.database import get_db
from app.core.exceptions import AppError
from app.models.user import User
from app.schemas.payment import MockPayRequest
from app.services.payment_service import process_payment_webhook, trigger_mock_payment

router = APIRouter(prefix="/api/payments", tags=["Payments"])


@router.post("/webhook")
async def payment_webhook(
    request: Request,
    x_signature: str | None = Header(default=None, alias="X-Signature"),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    raw_body = await request.body()
    return await process_payment_webhook(db, raw_body, x_signature)


@router.post("/mock-pay")
async def mock_pay(
    payload: MockPayRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    settings = get_settings()
    if not settings.EVAL_MODE and settings.ENVIRONMENT == "production":
        raise AppError(
            "MOCK_PAYMENT_DISABLED",
            "Mock payments are disabled in production mode",
            status.HTTP_403_FORBIDDEN,
        )
    return await trigger_mock_payment(db, payload.order_id, current_user)
