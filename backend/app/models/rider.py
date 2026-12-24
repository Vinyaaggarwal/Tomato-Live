from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin, UUIDPrimaryKeyMixin


class Rider(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "riders"
    __table_args__ = (
        CheckConstraint("capacity >= 1", name="ck_rider_capacity_positive"),
        CheckConstraint("active_assignments_count >= 0", name="ck_rider_active_non_negative"),
        CheckConstraint(
            "active_assignments_count <= capacity",
            name="ck_rider_active_within_capacity",
        ),
    )

    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    vehicle_type: Mapped[str] = mapped_column(String(50), default="bike", nullable=False)
    capacity: Mapped[int] = mapped_column(Integer, default=2, nullable=False)
    active_assignments_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_online: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    last_lng: Mapped[float | None] = mapped_column(Float, nullable=True)

    user: Mapped["User"] = relationship(back_populates="rider_profile")
