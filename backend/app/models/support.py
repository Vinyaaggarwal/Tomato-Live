import enum
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.base import UUIDPrimaryKeyMixin, utcnow


class DelayReason(str, enum.Enum):
    RESTAURANT_PREPARATION_DELAY = "RESTAURANT_PREPARATION_DELAY"
    NO_RIDER_AVAILABLE = "NO_RIDER_AVAILABLE"
    RIDER_PICKUP_DELAY = "RIDER_PICKUP_DELAY"
    DELIVERY_DELAY = "DELIVERY_DELAY"
    UNKNOWN = "UNKNOWN"


class DelayClassification(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "delay_classifications"

    order_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    reason: Mapped[DelayReason] = mapped_column(
        Enum(DelayReason, name="delay_reason", native_enum=False),
        default=DelayReason.UNKNOWN,
        nullable=False,
        index=True,
    )
    details: Mapped[str | None] = mapped_column(Text, nullable=True)
    classified_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
