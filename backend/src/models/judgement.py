from datetime import datetime

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from src.constants.workflow import TrialStage
from src.models.base import Base, new_id, utcnow

DEFAULT_JUDGEMENT_VERSION = "judge-v1"


class JudgementState(Base):
    """现用试闪判定版本的单行状态（id 固定为 default）。"""

    __tablename__ = "judgement_state"
    id: Mapped[str] = mapped_column(String(8), primary_key=True, default="default")
    active_version: Mapped[str] = mapped_column(String(40), default=DEFAULT_JUDGEMENT_VERSION,
                                                server_default=DEFAULT_JUDGEMENT_VERSION)
    epoch: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    updated_by: Mapped[str | None] = mapped_column(String(160), nullable=True)
    updated_at: Mapped[datetime | None] = mapped_column(nullable=True)


class BlindBatch(Base):
    """封存且已验明好坏的盲测通道批（CSV 行内含 ``verified`` 标签）。"""

    __tablename__ = "blind_batches"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    checksum: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    rows: Mapped[list] = mapped_column(JSON)
    good_count: Mapped[int] = mapped_column(Integer, default=0)
    bad_count: Mapped[int] = mapped_column(Integer, default=0)
    packs: Mapped[list] = mapped_column(JSON)
    author: Mapped[str] = mapped_column(String(160))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class BlindTrial(Base):
    """一次新旧版本同批盲测试跑及其启用裁决。"""

    __tablename__ = "blind_trials"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    label: Mapped[str] = mapped_column(String(100))
    batch_id: Mapped[str] = mapped_column(ForeignKey("blind_batches.id"), index=True)
    model_dataset_id: Mapped[str] = mapped_column(ForeignKey("datasets.id"), index=True)
    baseline_version: Mapped[str] = mapped_column(String(40))
    candidate_version: Mapped[str] = mapped_column(String(40))
    parameter: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(20), default=TrialStage.QUEUED.value, index=True)
    gate_passed: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    report: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    superseded_reason: Mapped[str | None] = mapped_column(String(200), nullable=True)
    lease: Mapped[str | None] = mapped_column(String(36), nullable=True)
    attempts: Mapped[int] = mapped_column(default=0)
    actor: Mapped[str] = mapped_column(String(160))
    created_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)
    started_at: Mapped[datetime | None] = mapped_column(nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(nullable=True)
    enabled_at: Mapped[datetime | None] = mapped_column(nullable=True)
