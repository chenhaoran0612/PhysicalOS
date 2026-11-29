"""Table of the records applications share with the open platform (issue #94). Kept apart from
``models.py``; registered by ``Database.create_all``. Every row carries ``org_id`` and is queried by it."""
from __future__ import annotations

from sqlalchemy import JSON, Float, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base
from .models import new_id, now


class WorkspaceRecord(Base):
    """One record (a task, an application, a run …) as an installation of the desktop application last sent it."""

    __tablename__ = "workspace_records"
    __table_args__ = (UniqueConstraint("org_id", "source", "kind", "record_id", name="uq_workspace_record"),
                      Index("ix_workspace_records_page", "org_id", "kind", "updated_at"))
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("wsr"))
    org_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    # Who sent it: "<user id>:<installation>". One person's two computers do not replace each other's records.
    source: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(20))
    record_id: Mapped[str] = mapped_column(String(100))           # the id the application knows it by
    title: Mapped[str] = mapped_column(String(200), default="")
    status: Mapped[str] = mapped_column(String(40), default="")
    task_id: Mapped[str] = mapped_column(String(100), default="")
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[float] = mapped_column(Float, default=now)   # when the record last changed, as the application says
    synced_at: Mapped[float] = mapped_column(Float, default=now)    # when the cloud received it
