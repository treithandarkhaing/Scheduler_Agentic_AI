"""Pydantic request and response schemas for Qualifications and Scheduling Requests."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

VALID_DAYS = {"Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"}


class QualificationModuleCreate(BaseModel):
    """Payload for creating a module under a Qualification with Learning Design hours."""

    module_order: int = Field(ge=1)
    module_code: str
    module_name: str
    duration_days: int | None = Field(default=None, ge=1)
    el_hours: Decimal = Decimal("0")
    fc_hours: Decimal = Decimal("0")
    as_hours: Decimal = Decimal("0")
    pp_hours: Decimal = Decimal("0")
    pi_hours: Decimal = Decimal("0")
    ap_hours: Decimal = Decimal("0")
    sa_hours: Decimal = Decimal("0")
    total_hours: Decimal | None = None

    @model_validator(mode="after")
    def compute_total(self):
        """Auto-sum total learning hours when not explicitly supplied."""
        if self.total_hours is None:
            self.total_hours = (
                self.el_hours + self.fc_hours + self.as_hours
                + self.pp_hours + self.pi_hours + self.ap_hours + self.sa_hours
            )
        return self


class QualificationCreate(BaseModel):
    """Payload for registering a new Qualification and optional initial modules."""

    code: str
    name: str
    mode: str = "Full-Time"
    default_duration_months: int | None = Field(default=None, ge=1, le=36)
    default_duration_days: int | None = Field(default=None, ge=1, le=730)
    description: str | None = None
    modules: list[QualificationModuleCreate] = Field(default_factory=list)


class SchedulingRequestCreate(BaseModel):
    """Payload for creating a COURSE, MODULE, or QUALIFICATION scheduling request."""

    request_type: str = Field(pattern="^(COURSE|MODULE|QUALIFICATION)$")
    qualification_id: UUID | None = None
    course_name: str | None = None
    module_code: str | None = None
    mode: str = "Full-Time"
    soc_date: date
    duration_months: int | None = Field(default=None, ge=1)
    duration_days: int | None = Field(default=None, ge=1)
    schedule_type: str = "CUSTOM"
    sync_session_days: list[str] = Field(default_factory=list)
    async_session_days: list[str] = Field(default_factory=list)
    holiday_countries: list[str] = Field(default_factory=list)
    weekday_timing: str | None = "19:00-22:00"
    weekend_timing: str | None = "10:00-13:00"
    instructor_observation: int | None = None
    mentor_observation: int | None = None
    assessor_observation: int | None = None
    observer_1: str | None = None
    observer_email_1: str | None = None
    observer_2: str | None = None
    observer_email_2: str | None = None
    source_system: str | None = None
    external_reference_id: str | None = None

    @model_validator(mode="after")
    def validate_request(self):
        """Enforce cross-field business rules for request type, duration, and days."""
        if self.request_type == "COURSE" and not self.course_name:
            raise ValueError("course_name is required for COURSE requests")
        if self.request_type == "MODULE" and not self.module_code:
            raise ValueError("module_code is required for MODULE requests")
        if self.request_type == "QUALIFICATION" and not (self.qualification_id or self.course_name):
            raise ValueError("qualification_id or course_name is required for QUALIFICATION requests")
        if not self.duration_months and not self.duration_days:
            raise ValueError("Either duration_months or duration_days must be provided")
        if not self.sync_session_days and not self.async_session_days:
            raise ValueError("At least one sync or async day must be provided")
        unknown = (set(self.sync_session_days) | set(self.async_session_days)) - VALID_DAYS
        if unknown:
            raise ValueError(f"Invalid day names: {', '.join(sorted(unknown))}")
        return self


class SchedulingRequestOut(BaseModel):
    """Serialized summary of a SchedulingRequest returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    request_type: str
    qualification_id: UUID | None = None
    course_name: str | None
    module_code: str | None
    mode: str | None = None
    soc_date: date
    eoc_date: date | None = None
    duration_months: int | None
    duration_days: int | None = None
    schedule_type: str
    sync_session_days: list[str]
    async_session_days: list[str]
    holiday_countries: list[str] = Field(default_factory=list)
    weekday_timing: str | None
    weekend_timing: str | None
    status: str
