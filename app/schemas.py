from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Register(BaseModel):
    organization: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=254, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
    password: str = Field(min_length=12, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.lower()

    @field_validator("organization")
    @classmethod
    def nonblank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("must not be blank")
        return value


class Login(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    organization_id: str
    email: str
    role: str


class InvitationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=3, max_length=254, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
    role: Literal["agent", "viewer"]

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.lower()


class InvitationToken(BaseModel):
    token: str
    expires_at: datetime


class InvitationAccept(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=32, max_length=256)
    password: str = Field(min_length=12, max_length=128)


class MemberRoleUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["agent", "viewer"]


class TicketCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=20000)

    @field_validator("title", "description")
    @classmethod
    def nonblank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("must not be blank")
        return value


class TicketOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    title: str
    description: str
    status: str
    created_at: datetime


class TicketCreateOut(TicketOut):
    automatic_analysis_id: str | None = None
    automatic_analysis_queue_status: Literal["enqueued", "failed", "uncertain"] | None = None


class TicketUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, min_length=1, max_length=20000)
    status: Literal["open", "in_progress", "closed"] | None = None

    @field_validator("title", "description")
    @classmethod
    def nonblank(cls, value: str | None) -> str | None:
        if value is not None:
            value = value.strip()
            if not value:
                raise ValueError("must not be blank")
        return value

    @model_validator(mode="after")
    def require_changes(self):
        if not self.model_fields_set or any(
            getattr(self, key) is None for key in self.model_fields_set
        ):
            raise ValueError("provide at least one non-null field")
        return self


class TicketPage(BaseModel):
    items: list[TicketOut]
    total: int
    limit: int
    offset: int


class TicketAnalysisOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    ticket_id: str
    model: str
    status: str
    category: str | None
    priority: str | None
    sentiment: str | None
    summary: str | None
    error: str | None
    queued_at: datetime | None
    processing_started_at: datetime | None
    created_at: datetime


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    filename: str
    status: str
    error: str | None
    queued_at: datetime | None
    processing_started_at: datetime | None
    created_at: datetime


class DocumentPage(BaseModel):
    items: list[DocumentOut]
    total: int
    limit: int
    offset: int


class Citation(BaseModel):
    document_id: str
    chunk_id: str
    filename: str
    page: int
    position: int


class AnswerOut(BaseModel):
    answer: str
    citations: list[Citation]


class WorkflowReview(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    decision: Literal["approve", "reject"]
    edited_answer: str | None = Field(default=None, min_length=1, max_length=12000)
    reason: str | None = Field(default=None, min_length=1, max_length=2000)

    @model_validator(mode="after")
    def require_rejection_reason(self):
        if self.decision == "reject" and not self.reason:
            raise ValueError("a reason is required when rejecting")
        return self


class WorkflowOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    ticket_id: str
    requested_by_id: str
    ticket_title: str
    ticket_description: str
    answer_model: str
    embedding_model: str
    embedding_dimensions: int
    escalate_high_priority: bool
    escalate_negative_sentiment: bool
    escalated: bool
    status: str
    analysis: dict | None
    escalation_reasons: list[str] | None
    generated_answer: str | None
    citations: list[dict] | None
    reviewed_answer: str | None
    review_reason: str | None
    reviewed_by_id: str | None
    reviewed_at: datetime | None
    error: str | None
    queued_at: datetime | None
    processing_started_at: datetime | None
    created_at: datetime


class WorkflowEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    actor_id: str | None
    action: str
    created_at: datetime


class JobRecoveryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    requested_by_id: str | None
    trigger: str
    kind: str
    job_id: str
    previous_status: str
    status: str
    created_at: datetime


class MonitoredJob(BaseModel):
    id: str
    ticket_id: str | None
    status: str
    created_at: datetime
    queued_at: datetime | None
    processing_started_at: datetime | None
    error: str | None
    stale: bool
    recovery_eligible: bool


class MonitoredJobPage(BaseModel):
    items: list[MonitoredJob]
    total: int
    limit: int
    offset: int
    stale_after_seconds: int


class AuditEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    actor_id: str
    action: str
    resource_type: str
    resource_id: str
    created_at: datetime
