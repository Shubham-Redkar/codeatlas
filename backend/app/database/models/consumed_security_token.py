from datetime import datetime

from sqlalchemy import DateTime, String, func
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class ConsumedSecurityToken(Base):
    """
    Durable replay-protection record for single-use security tokens.
    Keyed by (purpose, jti) so distinct security flows remain isolated across workers and restarts.
    """

    __tablename__ = "consumed_security_tokens"

    purpose: Mapped[str] = mapped_column(
        String(64),
        primary_key=True,
        nullable=False,
    )

    jti: Mapped[str] = mapped_column(
        String(64),
        primary_key=True,
        nullable=False,
    )

    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        index=True,
    )

    consumed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
