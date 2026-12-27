import uuid
from datetime import datetime, date
from decimal import Decimal
from sqlalchemy import String, Date, DateTime, Integer, Numeric, ForeignKey, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.database import Base


class Qualification(Base):
    __tablename__ = "qualifications"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(60), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(250), nullable=False)
    mode: Mapped[str] = mapped_column(String(30), default="Full-Time")
    default_duration_months: Mapped[int | None] = mapped_column(Integer)
    default_duration_days: Mapped[int | None] = mapped_column(Integer)
    description: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    modules: Mapped[list["QualificationModule"]] = relationship(
        back_populates="qualification", cascade="all, delete-orphan", order_by="QualificationModule.module_order"
    )


class QualificationModule(Base):
    __tablename__ = "qualification_modules"
    __table_args__ = (UniqueConstraint("qualification_id", "module_code", name="uq_qual_module_code"),)
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    qualification_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("qualifications.id", ondelete="CASCADE"), index=True
    )
    module_order: Mapped[int] = mapped_column(Integer, nullable=False)
    module_code: Mapped[str] = mapped_column(String(80), nullable=False)
    module_name: Mapped[str] = mapped_column(String(250), nullable=False)
    duration_days: Mapped[int | None] = mapped_column(Integer)
    el_hours: Mapped[Decimal] = mapped_column(Numeric(6, 2), default=0)
    fc_hours: Mapped[Decimal] = mapped_column(Numeric(6, 2), default=0)
    as_hours: Mapped[Decimal] = mapped_column(Numeric(6, 2), default=0)
    pp_hours: Mapped[Decimal] = mapped_column(Numeric(6, 2), default=0)
    pi_hours: Mapped[Decimal] = mapped_column(Numeric(6, 2), default=0)
    ap_hours: Mapped[Decimal] = mapped_column(Numeric(6, 2), default=0)
    sa_hours: Mapped[Decimal] = mapped_column(Numeric(6, 2), default=0)
    total_hours: Mapped[Decimal] = mapped_column(Numeric(7, 2), default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    qualification: Mapped[Qualification] = relationship(back_populates="modules")


class TopicTemplate(Base):
    __tablename__ = "topic_templates"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    module_code: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    session_order: Mapped[int] = mapped_column(Integer, nullable=False)
    session_day: Mapped[int] = mapped_column(Integer, nullable=False)
    session_code: Mapped[str | None] = mapped_column(String(80))
    session_type: Mapped[str] = mapped_column(String(10), nullable=False)
    delivery_mode: Mapped[str] = mapped_column(String(20), nullable=False)
    topic_details: Mapped[str] = mapped_column(Text, nullable=False)
    duration_hours: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    faculty_role: Mapped[str | None] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SchedulingRequest(Base):
    __tablename__ = "scheduling_requests"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    request_type: Mapped[str] = mapped_column(String(20), nullable=False)
    qualification_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("qualifications.id", ondelete="SET NULL")
    )
    course_name: Mapped[str | None] = mapped_column(String(150))
    module_code: Mapped[str | None] = mapped_column(String(100))
    mode: Mapped[str | None] = mapped_column(String(30), default="Full-Time")
    soc_date: Mapped[date] = mapped_column(Date, nullable=False)
    eoc_date: Mapped[date | None] = mapped_column(Date)
    duration_months: Mapped[int | None] = mapped_column(Integer)
    duration_days: Mapped[int | None] = mapped_column(Integer)
    schedule_type: Mapped[str] = mapped_column(String(20), default="CUSTOM")
    sync_session_days: Mapped[list] = mapped_column(JSONB, default=list)
    async_session_days: Mapped[list] = mapped_column(JSONB, default=list)
    weekday_timing: Mapped[str | None] = mapped_column(String(100))
    weekend_timing: Mapped[str | None] = mapped_column(String(100))
    instructor_observation: Mapped[int | None] = mapped_column(Integer)
    mentor_observation: Mapped[int | None] = mapped_column(Integer)
    assessor_observation: Mapped[int | None] = mapped_column(Integer)
    observer_1: Mapped[str | None] = mapped_column(String(120))
    observer_email_1: Mapped[str | None] = mapped_column(String(180))
    observer_2: Mapped[str | None] = mapped_column(String(120))
    observer_email_2: Mapped[str | None] = mapped_column(String(180))
    status: Mapped[str] = mapped_column(String(30), default="RECEIVED", index=True)
    source_system: Mapped[str | None] = mapped_column(String(100))
    external_reference_id: Mapped[str | None] = mapped_column(String(150))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    sessions: Mapped[list["ScheduledSession"]] = relationship(back_populates="request", cascade="all, delete-orphan")
    outputs: Mapped[list["ScheduleOutput"]] = relationship(back_populates="request", cascade="all, delete-orphan")


class Holiday(Base):
    __tablename__ = "holidays"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    holiday_date: Mapped[date] = mapped_column(Date, unique=True, nullable=False)
    holiday_name: Mapped[str | None] = mapped_column(String(200))
    country_code: Mapped[str | None] = mapped_column(String(10), default="SG")


class ScheduledSession(Base):
    __tablename__ = "scheduled_sessions"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    request_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("scheduling_requests.id", ondelete="CASCADE"), index=True
    )
    module_code: Mapped[str | None] = mapped_column(String(80))
    module_name: Mapped[str | None] = mapped_column(String(250))
    session_code: Mapped[str | None] = mapped_column(String(80))
    session_type: Mapped[str | None] = mapped_column(String(10))
    session_details: Mapped[str | None] = mapped_column(Text)
    duration_hours: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    faculty_name: Mapped[str | None] = mapped_column(String(120))
    session_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    day_name: Mapped[str] = mapped_column(String(12), nullable=False)
    session_mode: Mapped[str] = mapped_column(String(12), nullable=False)
    start_time: Mapped[str] = mapped_column(String(5), nullable=False)
    end_time: Mapped[str] = mapped_column(String(5), nullable=False)
    session_number: Mapped[int] = mapped_column(Integer, nullable=False)
    request: Mapped[SchedulingRequest] = relationship(back_populates="sessions")


class ScheduleOutput(Base):
    __tablename__ = "schedule_outputs"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    request_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("scheduling_requests.id", ondelete="CASCADE"), index=True
    )
    output_format: Mapped[str] = mapped_column(String(20), nullable=False)
    file_path: Mapped[str] = mapped_column(Text, nullable=False)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    request: Mapped[SchedulingRequest] = relationship(back_populates="outputs")


class AgentExecutionLog(Base):
    __tablename__ = "agent_execution_logs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    request_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    agent_name: Mapped[str] = mapped_column(String(80), nullable=False)
    action: Mapped[str] = mapped_column(String(120), nullable=False)
    outcome: Mapped[str] = mapped_column(String(30), nullable=False)
    details: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
