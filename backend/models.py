from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

CAMPUS_ZONES = (
    "Main Library",
    "Cafeteria",
    "Lecture Block A",
    "Sports Complex",
    "Admin Block",
)

ItemType = Literal["lost", "found"]
ReportType = Literal["LOST", "FOUND"]
ItemStatus = Literal["open", "matched", "verified", "recovered"]
LogLevel = Literal["info", "success", "warning", "error"]
VerifyOutcome = Literal["ASKING", "VERIFIED", "REJECTED", "LOCKED"]
StudentYear = Literal["1st Year", "2nd Year", "3rd Year", "4th Year"]


# ---------------------------------------------------------------------------
# Strict Pydantic Schemas
# ---------------------------------------------------------------------------


class PublicExtraction(BaseModel):
    """Publicly visible structured attributes extracted by Agent 1 (no hidden clues)."""

    model_config = ConfigDict(extra="forbid")

    item_category: str
    primary_colors: list[str]
    brand_or_model: str
    distinctive_marks: list[str]
    redacted_public_summary: str


class Agent1ExtractionResult(BaseModel):
    """Full internal output from Agent 1 including the 3 sealed verification clues."""

    item_category: str
    primary_colors: list[str]
    brand_or_model: str
    distinctive_marks: list[str]
    hidden_verification_clues: list[str] = Field(min_length=3, max_length=3)
    redacted_public_summary: str
    agent_reasoning: str


class PublicItemResponse(BaseModel):
    """Strict public representation of a Lost/Found item.

    Explicitly forbids and omits hidden_verification_clues, raw_description,
    embedding vectors, and recovery_pin.
    """

    model_config = ConfigDict(extra="forbid")

    id: str
    type: ItemType
    report_type: ReportType
    title: str
    zone: str
    timestamp: str
    image_data_url: str | None = None
    is_blurred: bool = False
    is_sample: bool = False
    status: ItemStatus
    extraction: PublicExtraction
    sealed_clues_count: int = 3


class ItemCreateRequest(BaseModel):
    report_type: Literal["LOST", "FOUND", "lost", "found"] | None = None
    type: Literal["LOST", "FOUND", "lost", "found"] | None = None
    title: str = Field(min_length=2, max_length=160)
    description: str = Field(min_length=5, max_length=2000)
    zone: str = Field(min_length=2, max_length=64)
    timestamp: str = Field(min_length=4, max_length=64)
    image_data_url: str | None = None

    @model_validator(mode="after")
    def validate_report_type_present(self) -> "ItemCreateRequest":
        raw = self.report_type or self.type
        if raw is None:
            raise ValueError("Either 'report_type' or 'type' ('LOST' or 'FOUND') is required.")
        upper = raw.upper()
        self.report_type = upper  # type: ignore[assignment]
        self.type = upper.lower()  # type: ignore[assignment]
        return self


class MatchResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    lost_item_id: str
    found_item_id: str
    confidence_score: int = Field(ge=0, le=100)
    vector_similarity: float
    zone_proximity_score: float
    zone_proximity_label: str
    causal_time_valid: bool
    matching_attributes: list[str]
    reasoning: str


class AgentLogResponse(BaseModel):
    id: int
    agent: str
    level: LogLevel
    action: str
    reasoning: str
    metadata: str | None = None
    timestamp: str


class ItemCreateResponse(BaseModel):
    item: PublicItemResponse
    matches: list[MatchResponse]
    logs: list[AgentLogResponse]


class ChatMessage(BaseModel):
    sender: Literal["agent", "user"]
    text: str
    timestamp: str | None = None


class VerificationStartResponse(BaseModel):
    session_id: str
    item_id: str
    outcome: VerifyOutcome
    history: list[ChatMessage]
    failed_attempts: int
    max_attempts: int = 2
    is_locked: bool = False


class VerificationSubmitRequest(BaseModel):
    answer: str = Field(min_length=1, max_length=1000)
    session_id: str | None = None


class SimulatedNotification(BaseModel):
    channel: Literal["Email", "WhatsApp"]
    recipient: str
    message: str
    sent_at: str


class VerificationSubmitResponse(BaseModel):
    session_id: str
    item_id: str
    outcome: VerifyOutcome
    agent_message: str
    clues_matched_count: int
    failed_attempts: int
    max_attempts: int = 2
    is_locked: bool = False
    history: list[ChatMessage]
    recovery_pin: str | None = None
    recovery_qr_data_url: str | None = None
    pickup_location: str | None = None
    unblurred_image_data_url: str | None = None
    notifications: list[SimulatedNotification] = Field(default_factory=list)


class WorkspaceBootstrapResponse(BaseModel):
    items: list[PublicItemResponse]
    matches: list[MatchResponse]
    logs: list[AgentLogResponse]


class StudentRegisterRequest(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=160)
    roll_number: str = Field(min_length=3, max_length=40)
    student_class: str = Field(min_length=1, max_length=40)
    year: StudentYear
    password: str = Field(min_length=8, max_length=128)


class StudentLoginRequest(BaseModel):
    identifier: str = Field(min_length=3, max_length=160)
    password: str = Field(min_length=1, max_length=128)


class StudentProfile(BaseModel):
    """Public student profile returned to the client (never includes password_hash)."""

    model_config = ConfigDict(extra="forbid")

    full_name: str
    email: str
    roll_number: str
    student_class: str
    year: StudentYear


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    student: StudentProfile


class ForgotEmailRequest(BaseModel):
    roll_number: str = Field(min_length=3, max_length=40)
    full_name: str | None = Field(default=None, max_length=120)
    student_class: str | None = Field(default=None, max_length=40)
    year: StudentYear | None = None


class ForgotEmailResponse(BaseModel):
    roll_number: str
    masked_email: str
    message: str


class ForgotPasswordRequest(BaseModel):
    identifier: str = Field(min_length=3, max_length=160)


class ForgotPasswordRequestResponse(BaseModel):
    message: str
    masked_email: str
    expires_in_minutes: int = 15
    delivery_mode: Literal["smtp", "dev_preview"]
    dev_reset_code: str | None = None


class ForgotPasswordResetRequest(BaseModel):
    identifier: str = Field(min_length=3, max_length=160)
    reset_code: str = Field(min_length=6, max_length=6)
    new_password: str = Field(min_length=8, max_length=128)


class ForgotPasswordResetResponse(BaseModel):
    message: str


def user_doc_to_profile(doc: dict[str, Any]) -> StudentProfile:
    return StudentProfile(
        full_name=str(doc["full_name"]),
        email=str(doc["email"]),
        roll_number=str(doc["roll_number"]),
        student_class=str(doc["student_class"]),
        year=doc["year"],
    )


def item_doc_to_public(doc: dict[str, Any]) -> PublicItemResponse:
    """Convert a MongoDB item document into a strict PublicItemResponse with zero secret leakage."""
    raw_type = str(doc.get("report_type") or doc.get("type") or "lost")
    norm_type: ItemType = "found" if raw_type.lower() == "found" else "lost"
    norm_report_type: ReportType = "FOUND" if norm_type == "found" else "LOST"
    raw_status = str(doc.get("status") or "open").lower()
    norm_status: ItemStatus = (
        raw_status
        if raw_status in ("open", "matched", "verified", "recovered")
        else "open"
    )  # type: ignore[assignment]

    is_found_unverified = norm_type == "found" and norm_status not in (
        "verified",
        "recovered",
    )
    visible_image = (
        (doc.get("blurred_image_data_url") or doc.get("image_data_url"))
        if is_found_unverified
        else doc.get("image_data_url")
    )
    clues = doc.get("hidden_verification_clues") or []
    return PublicItemResponse(
        id=str(doc["id"]),
        type=norm_type,
        report_type=norm_report_type,
        title=str(doc["title"]),
        zone=str(doc["zone"]),
        timestamp=str(doc["timestamp"]),
        image_data_url=visible_image,
        is_blurred=bool(is_found_unverified and visible_image),
        is_sample=bool(doc.get("is_sample", False)),
        status=norm_status,
        extraction=PublicExtraction(
            item_category=str(doc["item_category"]),
            primary_colors=[str(c) for c in (doc.get("primary_colors") or [])],
            brand_or_model=str(doc.get("brand_or_model") or "Unknown"),
            distinctive_marks=[str(m) for m in (doc.get("distinctive_marks") or [])],
            redacted_public_summary=str(doc["redacted_public_summary"]),
        ),
        sealed_clues_count=len(clues),
    )


def match_doc_to_response(doc: dict[str, Any]) -> MatchResponse:
    return MatchResponse(
        id=str(doc["id"]),
        lost_item_id=str(doc["lost_item_id"]),
        found_item_id=str(doc["found_item_id"]),
        confidence_score=int(doc["confidence_score"]),
        vector_similarity=round(float(doc.get("vector_similarity", 0.0)), 4),
        zone_proximity_score=round(float(doc.get("zone_proximity_score", 0.0)), 4),
        zone_proximity_label=str(doc["zone_proximity_label"]),
        causal_time_valid=bool(doc.get("causal_time_valid", True)),
        matching_attributes=[str(a) for a in (doc.get("matching_attributes") or [])],
        reasoning=str(doc["reasoning"]),
    )


def log_doc_to_response(doc: dict[str, Any]) -> AgentLogResponse:
    return AgentLogResponse(
        id=int(doc["id"]),
        agent=str(doc["agent"]),
        level=doc["level"],
        action=str(doc["action"]),
        reasoning=str(doc["reasoning"]),
        metadata=doc.get("metadata_text"),
        timestamp=str(doc["timestamp"]),
    )
