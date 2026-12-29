"""SQLAlchemy ORM models aligned with sql/schema.sql.

Tables:
- qualifications / qualification_modules: program catalog and Learning Design hours.
- topic_templates: reusable session templates keyed by module_code.
- scheduling_requests / scheduled_sessions / schedule_outputs: cohort schedules and exports.
- holidays: country-scoped public holidays excluded during scheduling.
- faculty_members: faculty directory for bulk assignment and clash detection.
- agent_execution_logs: audit trail of multi-agent scheduling runs.
- users: JWT-authenticated accounts with ADMIN / PM / LA roles.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base


class Qualification(Base):
    """Top-level program/qualification catalog entry (e.g. ADAP-FDAD, PDDS-FT)."""

    __tablename__ = "qualifications"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(60), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(250), nullable=False)
    mode: Mapped[str] = mapped_column(String(30), nullable=False, default="Full-Time", server_default="Full-Time")
    default_duration_months: Mapped[int | None] = mapped_column(Integer)
    default_duration_days: Mapped[int | None] = mapped_column(Integer)
    description: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    modules: Mapped[list["QualificationModule"]] = relationship(
        back_populates="qualification",
        cascade="all, delete-orphan",
        order_by="QualificationModule.module_order",
    )


class QualificationModule(Base):
    """Module belonging to a Qualification, storing planned Learning Design hours."""

    __tablename__ = "qualification_modules"
    __table_args__ = (
        UniqueConstraint("qualification_id", "module_code", name="uq_qual_module_code"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    qualification_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("qualifications.id", ondelete="CASCADE"), nullable=False, index=True
    )
    module_order: Mapped[int] = mapped_column(Integer, nullable=False)
    module_code: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    module_name: Mapped[str] = mapped_column(String(250), nullable=False)
    # Learning days derived from Topics Master (MAX(session_day) - MIN(session_day) + 1)
    duration_days: Mapped[int | None] = mapped_column(Integer)
    el_hours: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False, default=0, server_default="0")
    fc_hours: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False, default=0, server_default="0")
    as_hours: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False, default=0, server_default="0")
    pp_hours: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False, default=0, server_default="0")
    pi_hours: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False, default=0, server_default="0")
    ap_hours: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False, default=0, server_default="0")
    sa_hours: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False, default=0, server_default="0")
    total_hours: Mapped[Decimal] = mapped_column(Numeric(7, 2), nullable=False, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    qualification: Mapped[Qualification] = relationship(back_populates="modules")


class TopicTemplate(Base):
    """Reusable Topics Master row defining one session template within a module."""

    __tablename__ = "topic_templates"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    module_code: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    session_order: Mapped[int] = mapped_column(Integer, nullable=False)
    session_day: Mapped[int] = mapped_column(Integer, nullable=False)
    session_code: Mapped[str | None] = mapped_column(String(80))
    session_type: Mapped[str] = mapped_column(String(10), nullable=False)
    # Exact Session Mode label preserved from Topics Master (e.g. KN-Async, MS-Sync (M), SA-Sync)
    delivery_mode: Mapped[str] = mapped_column(String(40), nullable=False)
    topic_details: Mapped[str] = mapped_column(Text, nullable=False)
    duration_hours: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    faculty_role: Mapped[str | None] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SchedulingRequest(Base):
    """Cohort scheduling request driving deterministic session generation."""

    __tablename__ = "scheduling_requests"
    __table_args__ = (
        CheckConstraint(
            "request_type IN ('COURSE','MODULE','QUALIFICATION')",
            name="ck_scheduling_requests_type",
        ),
        CheckConstraint(
            "duration_months IS NULL OR duration_months >= 1",
            name="ck_scheduling_requests_duration_months",
        ),
        CheckConstraint(
            "duration_days IS NULL OR duration_days >= 1",
            name="ck_scheduling_requests_duration_days",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    request_type: Mapped[str] = mapped_column(String(20), nullable=False)
    qualification_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("qualifications.id", ondelete="SET NULL"), index=True
    )
    course_name: Mapped[str | None] = mapped_column(String(150))
    module_code: Mapped[str | None] = mapped_column(String(100))
    mode: Mapped[str | None] = mapped_column(String(30), default="Full-Time")
    soc_date: Mapped[date] = mapped_column(Date, nullable=False)
    eoc_date: Mapped[date | None] = mapped_column(Date)
    duration_months: Mapped[int | None] = mapped_column(Integer)
    duration_days: Mapped[int | None] = mapped_column(Integer)
    schedule_type: Mapped[str] = mapped_column(String(20), nullable=False, default="CUSTOM", server_default="CUSTOM")
    sync_session_days: Mapped[list] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    async_session_days: Mapped[list] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    holiday_countries: Mapped[list] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    weekday_timing: Mapped[str | None] = mapped_column(String(100))
    weekend_timing: Mapped[str | None] = mapped_column(String(100))
    instructor_observation: Mapped[int | None] = mapped_column(Integer)
    mentor_observation: Mapped[int | None] = mapped_column(Integer)
    assessor_observation: Mapped[int | None] = mapped_column(Integer)
    observer_1: Mapped[str | None] = mapped_column(String(120))
    observer_email_1: Mapped[str | None] = mapped_column(String(180))
    observer_2: Mapped[str | None] = mapped_column(String(120))
    observer_email_2: Mapped[str | None] = mapped_column(String(180))
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="RECEIVED", server_default="RECEIVED", index=True)
    source_system: Mapped[str | None] = mapped_column(String(100))
    external_reference_id: Mapped[str | None] = mapped_column(String(150))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    sessions: Mapped[list["ScheduledSession"]] = relationship(back_populates="request", cascade="all, delete-orphan")
    outputs: Mapped[list["ScheduleOutput"]] = relationship(back_populates="request", cascade="all, delete-orphan")


class Holiday(Base):
    """Country-scoped public holiday excluded from available scheduling dates."""

    __tablename__ = "holidays"
    __table_args__ = (
        # Composite unique constraint allows the same date across different countries.
        UniqueConstraint("holiday_date", "country_code", name="uq_holiday_date_country"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    holiday_date: Mapped[date] = mapped_column(Date, nullable=False)
    holiday_name: Mapped[str | None] = mapped_column(String(200))
    country_code: Mapped[str] = mapped_column(
        String(10), nullable=False, default="SG", server_default="SG", index=True
    )


class ScheduledSession(Base):
    """Concrete dated session generated for a specific cohort SchedulingRequest."""

    __tablename__ = "scheduled_sessions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    request_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("scheduling_requests.id", ondelete="CASCADE"), nullable=False, index=True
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
    # Exact Session Mode label copied from TopicTemplate (e.g. KN-Async, MS-Sync (M))
    session_mode: Mapped[str] = mapped_column(String(40), nullable=False)
    start_time: Mapped[str] = mapped_column(String(5), nullable=False)
    end_time: Mapped[str] = mapped_column(String(5), nullable=False)
    session_number: Mapped[int] = mapped_column(Integer, nullable=False)

    request: Mapped[SchedulingRequest] = relationship(back_populates="sessions")


class ScheduleOutput(Base):
    """Record of an exported schedule artifact (EXCEL, PDF, or SMS_IMPORT)."""

    __tablename__ = "schedule_outputs"
    __table_args__ = (
        CheckConstraint(
            "output_format IN ('EXCEL','PDF','SMS_IMPORT')",
            name="ck_schedule_outputs_format",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    request_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("scheduling_requests.id", ondelete="CASCADE"), nullable=False, index=True
    )
    output_format: Mapped[str] = mapped_column(String(20), nullable=False)
    file_path: Mapped[str] = mapped_column(Text, nullable=False)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    request: Mapped[SchedulingRequest] = relationship(back_populates="outputs")


class AgentExecutionLog(Base):
    """Audit log entry produced by each agent during scheduling execution."""

    __tablename__ = "agent_execution_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    # Intentionally not a strict FK so historical run logs can persist if needed;
    # schedule delete endpoints clean up associated logs explicitly.
    request_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    agent_name: Mapped[str] = mapped_column(String(80), nullable=False)
    action: Mapped[str] = mapped_column(String(120), nullable=False)
    outcome: Mapped[str] = mapped_column(String(30), nullable=False)
    details: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class FacultyMember(Base):
    """Faculty directory record used for bulk assignment and clash detection."""

    __tablename__ = "faculty_members"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(150), unique=True, nullable=False)
    role: Mapped[str] = mapped_column(String(60), nullable=False, default="Lecturer", server_default="Lecturer")
    email: Mapped[str | None] = mapped_column(String(160))
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("TRUE"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class User(Base):
    """Authenticated user account with role-based access control (ADMIN, PM, LA)."""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('ADMIN','PM','LA')", name="ck_users_role"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    username: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(150), nullable=False)
    email: Mapped[str | None] = mapped_column(String(160))
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False, default="LA", server_default="LA")
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("TRUE"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
