from __future__ import annotations

import base64
import logging
import os
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from threading import Lock
from typing import Any

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from google import genai
from pymongo import DESCENDING
from pymongo.database import Database
from pymongo.errors import DuplicateKeyError

from .agents import (
    CoordinatorAgent,
    GeminiClientProtocol,
    IntakeVisionAgent,
    MatchCandidateInput,
    MatcherAgent,
    VerificationAgent,
)
from .auth import (
    MAX_RESET_ATTEMPTS,
    RESET_CODE_TTL_MINUTES,
    create_access_token,
    generate_reset_code,
    get_current_student,
    hash_password,
    is_valid_email,
    mask_email,
    send_reset_email,
    verify_password,
)
from .database import close_db, get_database, get_db, get_db_mode, init_db
from .models import (
    CAMPUS_ZONES,
    AgentLogResponse,
    AuthResponse,
    ChatMessage,
    ForgotEmailRequest,
    ForgotEmailResponse,
    ForgotPasswordRequest,
    ForgotPasswordRequestResponse,
    ForgotPasswordResetRequest,
    ForgotPasswordResetResponse,
    ItemCreateRequest,
    ItemCreateResponse,
    ItemType,
    MatchResponse,
    PublicItemResponse,
    StudentLoginRequest,
    StudentProfile,
    StudentRegisterRequest,
    VerificationStartResponse,
    VerificationSubmitRequest,
    VerificationSubmitResponse,
    WorkspaceBootstrapResponse,
    item_doc_to_public,
    log_doc_to_response,
    match_doc_to_response,
    user_doc_to_profile,
)
from .security import (
    SlidingWindowRateLimiter,
    create_blurred_data_url,
    parse_and_validate_image_data_url,
    redact_pii,
    sanitize_text,
    validate_image_upload,
)
from .seed import seed_sample_data

_BACKEND_ENV = Path(__file__).resolve().parent / ".env"
_ROOT_ENV = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(_BACKEND_ENV)
load_dotenv(_ROOT_ENV, override=False)

logger = logging.getLogger("findback.main")
verify_rate_limiter = SlidingWindowRateLimiter(max_requests=20, window_seconds=60)
recovery_rate_limiter = SlidingWindowRateLimiter(max_requests=20, window_seconds=60)
auth_rate_limiter = SlidingWindowRateLimiter(max_requests=30, window_seconds=60)
MAX_FAILED_ATTEMPTS = 2
_log_id_lock = Lock()


@lru_cache(maxsize=1)
def _cached_gemini_client(api_key: str) -> genai.Client:
    return genai.Client(api_key=api_key)


def get_gemini_client() -> GeminiClientProtocol | None:
    """Dependency-injected Gemini SDK client using server-side GEMINI_API_KEY, or None for fallback."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key or api_key in ("your_gemini_api_key_here", "AIzaSyYourActualGeminiApiKeyHere"):
        logger.warning("GEMINI_API_KEY missing or placeholder; using deterministic fallback agents.")
        return None
    return _cached_gemini_client(api_key)


def _add_log(
    db: Database,
    agent: str,
    action: str,
    reasoning: str,
    level: str = "info",
    metadata_text: str | None = None,
) -> dict[str, Any]:
    with _log_id_lock:
        last = db.agent_logs.find_one(sort=[("id", DESCENDING)])
        next_id = (int(last["id"]) + 1) if last else 1
        entry: dict[str, Any] = {
            "id": next_id,
            "agent": agent,
            "level": level,
            "action": action[:240],
            "reasoning": reasoning,
            "metadata_text": metadata_text,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        db.agent_logs.insert_one(dict(entry))
    return entry


def _doc_to_match_input(doc: dict[str, Any]) -> MatchCandidateInput:
    return MatchCandidateInput(
        id=str(doc["id"]),
        type=str(doc["type"]),
        title=str(doc["title"]),
        zone=str(doc["zone"]),
        timestamp=str(doc["timestamp"]),
        item_category=str(doc["item_category"]),
        primary_colors=[str(c) for c in (doc.get("primary_colors") or [])],
        brand_or_model=str(doc.get("brand_or_model") or "Unknown"),
        distinctive_marks=[str(m) for m in (doc.get("distinctive_marks") or [])],
        redacted_public_summary=str(doc["redacted_public_summary"]),
        embedding=doc.get("embedding"),
    )


def _run_matcher_for_item(
    db: Database,
    target_doc: dict[str, Any],
    client: GeminiClientProtocol | None,
) -> tuple[list[MatchResponse], list[dict[str, Any]], str, int, list[dict[str, Any]]]:
    opposite_type = "found" if target_doc["type"] == "lost" else "lost"
    opposite_docs = list(
        db.items.find(
            {
                "type": opposite_type,
                "status": {"$nin": ["verified", "recovered", "VERIFIED", "RECOVERED"]},
            }
        )
    )

    created_logs: list[dict[str, Any]] = []
    if not opposite_docs:
        log = _add_log(
            db,
            agent="Agent 2 · Matcher",
            action=f'No opposite-pool items for "{target_doc["title"]}"',
            reasoning="Waiting for matching opposite-pool reports.",
            level="info",
        )
        created_logs.append(log)
        return [], [], "No opposite-pool items available.", 0, created_logs

    matcher = MatcherAgent(client)
    batch = matcher.find_matches(
        target=_doc_to_match_input(target_doc),
        opposite_items=[_doc_to_match_input(doc) for doc in opposite_docs],
    )

    for rej in batch.rejected:
        log = _add_log(
            db,
            agent="Agent 2 · Matcher",
            action=f"Rejected pair {rej.lost_item_id} -> {rej.found_item_id}",
            reasoning=rej.reason,
            level="warning",
            metadata_text="causal_time_valid=false",
        )
        created_logs.append(log)

    persisted_matches: list[dict[str, Any]] = []
    for scored in batch.matches:
        match_id = f"{scored.lost_item_id}__{scored.found_item_id}"
        match_doc: dict[str, Any] = {
            "id": match_id,
            "lost_item_id": scored.lost_item_id,
            "found_item_id": scored.found_item_id,
            "confidence_score": scored.confidence_score,
            "vector_similarity": scored.vector_similarity,
            "zone_proximity_score": scored.zone_proximity_score,
            "zone_proximity_label": scored.zone_proximity_label,
            "causal_time_valid": scored.causal_time_valid,
            "matching_attributes": scored.matching_attributes,
            "reasoning": scored.reasoning,
            "created_at": datetime.now(timezone.utc),
        }
        db.matches.replace_one({"id": match_id}, match_doc, upsert=True)
        persisted_matches.append(match_doc)

        db.items.update_one(
            {"id": scored.lost_item_id, "status": {"$in": ["open", "OPEN"]}},
            {"$set": {"status": "matched"}},
        )
        db.items.update_one(
            {"id": scored.found_item_id, "status": {"$in": ["open", "OPEN"]}},
            {"$set": {"status": "matched"}},
        )

    summary_log = _add_log(
        db,
        agent="Agent 2 · Matcher",
        action=f"Completed scan ({len(persisted_matches)} valid match(es) >=40%)",
        reasoning=batch.summary_reasoning,
        level="success" if persisted_matches else "info",
        metadata_text=f"LLM calls: {batch.llm_calls_made} (top-3 pre-filtered) | Rejected causal: {len(batch.rejected)}",
    )
    created_logs.append(summary_log)

    rejected_dicts = [
        {
            "lost_item_id": r.lost_item_id,
            "found_item_id": r.found_item_id,
            "reason": r.reason,
            "causal_time_valid": r.causal_time_valid,
        }
        for r in batch.rejected
    ]

    return (
        [match_doc_to_response(m) for m in persisted_matches],
        rejected_dicts,
        batch.summary_reasoning,
        batch.llm_calls_made,
        created_logs,
    )


def _create_item_pipeline(
    db: Database,
    client: GeminiClientProtocol | None,
    reporter: StudentProfile,
    item_type: ItemType,
    raw_title: str,
    raw_description: str,
    raw_zone: str,
    raw_timestamp: str,
    image_bytes: bytes | None,
    image_mime: str | None,
    normalized_data_url: str | None,
) -> ItemCreateResponse:
    title = redact_pii(sanitize_text(raw_title, max_length=160))
    description = sanitize_text(raw_description, max_length=2000)
    zone = sanitize_text(raw_zone, max_length=64)
    timestamp = sanitize_text(raw_timestamp, max_length=64)

    if len(title) < 2:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Item title must be at least 2 characters after sanitization.",
        )
    if len(description) < 5:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Description must be at least 5 characters after sanitization.",
        )
    if zone not in CAMPUS_ZONES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Invalid campus zone '{zone}'. Must be one of {CAMPUS_ZONES}.",
        )

    norm_type: ItemType = "found" if str(item_type).lower() == "found" else "lost"
    norm_report_type = "FOUND" if norm_type == "found" else "LOST"

    intake_log = _add_log(
        db,
        agent="Coordinator",
        action=f'Received {norm_report_type} report: "{title}"',
        reasoning="Dispatching to Agent 1 (Intake & Vision) for PII redaction and clue sealing.",
        level="info",
    )

    agent1 = IntakeVisionAgent(client)
    extraction, embedding = agent1.analyze(
        report_type=norm_type,
        title=title,
        description=description,
        zone=zone,
        timestamp=timestamp,
        image_bytes=image_bytes,
        image_mime=image_mime,
    )

    blurred_url: str | None = None
    if norm_type == "found" and image_bytes is not None:
        blurred_url = create_blurred_data_url(image_bytes)

    item_id = f"item-{uuid.uuid4().hex[:10]}"
    item_doc: dict[str, Any] = {
        "id": item_id,
        "type": norm_type,
        "report_type": norm_report_type,
        "title": title,
        "raw_description": description,
        "zone": zone,
        "timestamp": timestamp,
        "image_data_url": normalized_data_url,
        "blurred_image_data_url": blurred_url,
        "status": "open",
        "is_sample": False,
        "item_category": extraction.item_category,
        "primary_colors": extraction.primary_colors,
        "brand_or_model": extraction.brand_or_model,
        "distinctive_marks": extraction.distinctive_marks,
        "redacted_public_summary": extraction.redacted_public_summary,
        "hidden_verification_clues": extraction.hidden_verification_clues,
        "embedding": embedding,
        "recovery_pin": None,
        "recovery_qr_data_url": None,
        "pickup_location": None,
        "reporter_roll_number": reporter.roll_number,
        "reporter_name": reporter.full_name,
        "reporter_class": reporter.student_class,
        "reporter_year": reporter.year,
        "created_at": datetime.now(timezone.utc),
    }
    db.items.insert_one(dict(item_doc))

    agent1_log = _add_log(
        db,
        agent="Agent 1 · Intake & Vision",
        action=f'Extracted JSON & sealed 3 clues for "{title}"',
        reasoning=extraction.agent_reasoning,
        level="success",
        metadata_text=f"Category: {extraction.item_category} · Brand: {extraction.brand_or_model} · Embedding cached ({len(embedding)} dims)",
    )

    matches, _, _, _, match_logs = _run_matcher_for_item(db, item_doc, client)
    refreshed_item = db.items.find_one({"id": item_id}, {"_id": 0}) or item_doc

    all_new_logs = [intake_log, agent1_log, *match_logs]
    return ItemCreateResponse(
        item=item_doc_to_public(refreshed_item),
        matches=matches,
        logs=[log_doc_to_response(lg) for lg in all_new_logs],
    )


def _parse_history(raw: Any) -> list[ChatMessage]:
    if not isinstance(raw, list):
        return []
    return [ChatMessage.model_validate(item) for item in raw if isinstance(item, dict)]


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db = get_database()
    init_db(db)
    seed_sample_data(db)
    try:
        yield
    finally:
        close_db()


app = FastAPI(
    title="FindBack AI — Multi-Agent Campus Lost & Found API",
    version="2.0.0",
    lifespan=lifespan,
)

allowed_origins = [
    origin.strip()
    for origin in os.getenv(
        "ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
    ).split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health_check() -> dict[str, Any]:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    return {
        "status": "ok",
        "db_backend": get_db_mode(),
        "gemini_configured": bool(
            api_key
            and api_key not in ("your_gemini_api_key_here", "AIzaSyYourActualGeminiApiKeyHere")
        ),
    }


@app.post("/api/auth/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def register_student(
    payload: StudentRegisterRequest,
    db: Database = Depends(get_db),
) -> AuthResponse:
    full_name = sanitize_text(payload.full_name, max_length=120)
    email = sanitize_text(payload.email, max_length=160).lower()
    roll_number = sanitize_text(payload.roll_number, max_length=40).upper()
    student_class = sanitize_text(payload.student_class, max_length=40)
    auth_rate_limiter.check_and_record(f"register:{email}")

    if len(full_name) < 2:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Please enter your full name.",
        )
    if not is_valid_email(email):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Please enter a valid college email address.",
        )
    if len(roll_number) < 3:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Please enter a valid registration / roll number.",
        )
    if not student_class:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Please enter your class or section.",
        )

    if db.users.find_one({"email": email}):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this college email already exists.",
        )
    if db.users.find_one({"roll_number": roll_number}):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this registration / roll number already exists.",
        )

    user_doc: dict[str, Any] = {
        "full_name": full_name,
        "email": email,
        "roll_number": roll_number,
        "student_class": student_class,
        "year": payload.year,
        "password_hash": hash_password(payload.password),
        "created_at": datetime.now(timezone.utc),
    }
    try:
        db.users.insert_one(dict(user_doc))
    except DuplicateKeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Student email or registration number is already registered.",
        ) from exc

    profile = user_doc_to_profile(user_doc)
    token = create_access_token(profile)
    return AuthResponse(access_token=token, student=profile)


@app.post("/api/auth/login", response_model=AuthResponse)
def login_student(
    payload: StudentLoginRequest,
    db: Database = Depends(get_db),
) -> AuthResponse:
    raw_identifier = sanitize_text(payload.identifier, max_length=160)
    email_lookup = raw_identifier.lower()
    roll_lookup = raw_identifier.upper()
    auth_rate_limiter.check_and_record(f"login:{email_lookup}")

    user_doc = db.users.find_one(
        {"$or": [{"email": email_lookup}, {"roll_number": roll_lookup}]}
    )
    if not user_doc or not verify_password(payload.password, str(user_doc["password_hash"])):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email/roll number or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    profile = user_doc_to_profile(user_doc)
    token = create_access_token(profile)
    return AuthResponse(access_token=token, student=profile)


@app.get("/api/auth/me", response_model=StudentProfile)
def get_me(current_student: StudentProfile = Depends(get_current_student)) -> StudentProfile:
    return current_student


@app.post("/api/auth/forgot-email", response_model=ForgotEmailResponse)
def forgot_registered_email(
    payload: ForgotEmailRequest,
    db: Database = Depends(get_db),
) -> ForgotEmailResponse:
    roll_number = sanitize_text(payload.roll_number, max_length=40).upper()
    recovery_rate_limiter.check_and_record(f"forgot-email:{roll_number}")

    full_name = sanitize_text(payload.full_name or "", max_length=120)
    student_class = sanitize_text(payload.student_class or "", max_length=40)

    if not full_name and not (student_class and payload.year):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Provide your Full Name (or Class and Year) alongside your Registration / Roll Number.",
        )

    user_doc = db.users.find_one({"roll_number": roll_number})
    if not user_doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No matching student record found.",
        )

    name_matches = bool(
        full_name and str(user_doc.get("full_name", "")).strip().lower() == full_name.lower()
    )
    class_year_matches = bool(
        student_class
        and payload.year
        and str(user_doc.get("student_class", "")).strip().lower() == student_class.lower()
        and str(user_doc.get("year", "")) == payload.year
    )
    if not (name_matches or class_year_matches):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No matching student record found.",
        )

    masked = mask_email(str(user_doc["email"]))
    return ForgotEmailResponse(
        roll_number=roll_number,
        masked_email=masked,
        message=f"Found registered account for {roll_number}. You can sign in using {masked} or your roll number.",
    )


@app.post("/api/auth/forgot-password/request", response_model=ForgotPasswordRequestResponse)
def request_password_reset(
    payload: ForgotPasswordRequest,
    db: Database = Depends(get_db),
) -> ForgotPasswordRequestResponse:
    raw_identifier = sanitize_text(payload.identifier, max_length=160)
    email_lookup = raw_identifier.lower()
    roll_lookup = raw_identifier.upper()
    auth_rate_limiter.check_and_record(f"login:{email_lookup}")
    recovery_rate_limiter.check_and_record(f"forgot-pw-req:{email_lookup}")

    user_doc = db.users.find_one(
        {"$or": [{"email": email_lookup}, {"roll_number": roll_lookup}]}
    )
    if not user_doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No matching student account found for that email or roll number.",
        )

    reset_code = generate_reset_code()
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=RESET_CODE_TTL_MINUTES)

    db.users.update_one(
        {"roll_number": user_doc["roll_number"]},
        {
            "$set": {
                "reset_code_hash": hash_password(reset_code),
                "reset_expires_at": expires_at,
                "reset_attempts": 0,
            }
        },
    )

    sent_via_smtp = False
    try:
        sent_via_smtp = send_reset_email(
            to_email=str(user_doc["email"]),
            full_name=str(user_doc["full_name"]),
            reset_code=reset_code,
        )
    except Exception as exc:
        logger.warning("SMTP send failed (%s); falling back to local preview.", exc)
        sent_via_smtp = False

    masked = mask_email(str(user_doc["email"]))
    return ForgotPasswordRequestResponse(
        message=(
            f"A 6-digit reset code has been sent to {masked}."
            if sent_via_smtp
            else f"Reset code generated for {masked} (valid for {RESET_CODE_TTL_MINUTES} minutes)."
        ),
        masked_email=masked,
        expires_in_minutes=RESET_CODE_TTL_MINUTES,
        delivery_mode="smtp" if sent_via_smtp else "dev_preview",
        dev_reset_code=None if sent_via_smtp else reset_code,
    )


@app.post("/api/auth/forgot-password/reset", response_model=ForgotPasswordResetResponse)
def confirm_password_reset(
    payload: ForgotPasswordResetRequest,
    db: Database = Depends(get_db),
) -> ForgotPasswordResetResponse:
    raw_identifier = sanitize_text(payload.identifier, max_length=160)
    email_lookup = raw_identifier.lower()
    roll_lookup = raw_identifier.upper()
    auth_rate_limiter.check_and_record(f"login:{email_lookup}")
    recovery_rate_limiter.check_and_record(f"forgot-pw-reset:{email_lookup}")

    user_doc = db.users.find_one(
        {"$or": [{"email": email_lookup}, {"roll_number": roll_lookup}]}
    )
    if not user_doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No matching student account found.",
        )

    reset_hash = user_doc.get("reset_code_hash")
    expires_at = user_doc.get("reset_expires_at")
    attempts = int(user_doc.get("reset_attempts", 0))

    if not reset_hash or not expires_at:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No active password reset request found. Please request a new code.",
        )

    if attempts >= MAX_RESET_ATTEMPTS:
        db.users.update_one(
            {"roll_number": user_doc["roll_number"]},
            {"$unset": {"reset_code_hash": "", "reset_expires_at": "", "reset_attempts": ""}},
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many invalid reset attempts. Please request a new reset code.",
        )

    if isinstance(expires_at, datetime) and expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)

    if datetime.now(timezone.utc) > expires_at:
        db.users.update_one(
            {"roll_number": user_doc["roll_number"]},
            {"$unset": {"reset_code_hash": "", "reset_expires_at": "", "reset_attempts": ""}},
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Reset code has expired. Please request a new one.",
        )

    code_clean = sanitize_text(payload.reset_code, max_length=6)
    if not code_clean.isdigit() or not verify_password(code_clean, str(reset_hash)):
        new_attempts = attempts + 1
        if new_attempts >= MAX_RESET_ATTEMPTS:
            db.users.update_one(
                {"roll_number": user_doc["roll_number"]},
                {"$unset": {"reset_code_hash": "", "reset_expires_at": "", "reset_attempts": ""}},
            )
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many invalid reset attempts. Please request a new reset code.",
            )
        db.users.update_one(
            {"roll_number": user_doc["roll_number"]},
            {"$set": {"reset_attempts": new_attempts}},
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid reset code. {MAX_RESET_ATTEMPTS - new_attempts} attempt(s) remaining.",
        )

    db.users.update_one(
        {"roll_number": user_doc["roll_number"]},
        {
            "$set": {"password_hash": hash_password(payload.new_password)},
            "$unset": {"reset_code_hash": "", "reset_expires_at": "", "reset_attempts": ""},
        },
    )
    return ForgotPasswordResetResponse(
        message="Password updated successfully. You can now sign in with your new password."
    )


@app.get("/api/bootstrap", response_model=WorkspaceBootstrapResponse)
def get_bootstrap(
    _student: StudentProfile = Depends(get_current_student),
    db: Database = Depends(get_db),
) -> WorkspaceBootstrapResponse:
    items = list(db.items.find().sort("created_at", DESCENDING))
    matches = list(db.matches.find().sort("confidence_score", DESCENDING))
    logs = list(db.agent_logs.find().sort("id", DESCENDING).limit(100))
    return WorkspaceBootstrapResponse(
        items=[item_doc_to_public(i) for i in items],
        matches=[match_doc_to_response(m) for m in matches],
        logs=[log_doc_to_response(lg) for lg in logs],
    )


@app.get("/api/items", response_model=list[PublicItemResponse])
def list_items(
    type: str | None = None,
    _student: StudentProfile = Depends(get_current_student),
    db: Database = Depends(get_db),
) -> list[PublicItemResponse]:
    query: dict[str, Any] = {}
    if type is not None:
        norm = type.strip().lower()
        if norm not in ("lost", "found"):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Filter 'type' must be 'lost' or 'found'.",
            )
        query = {"type": norm}
    rows = list(db.items.find(query).sort("created_at", DESCENDING))
    return [item_doc_to_public(row) for row in rows]


@app.get("/api/items/{item_id}", response_model=PublicItemResponse)
def get_item(
    item_id: str,
    _student: StudentProfile = Depends(get_current_student),
    db: Database = Depends(get_db),
) -> PublicItemResponse:
    row = db.items.find_one({"id": item_id})
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Item not found.")
    return item_doc_to_public(row)


@app.post("/api/items", response_model=ItemCreateResponse, status_code=status.HTTP_201_CREATED)
def create_item_json(
    payload: ItemCreateRequest,
    current_student: StudentProfile = Depends(get_current_student),
    db: Database = Depends(get_db),
    client: GeminiClientProtocol | None = Depends(get_gemini_client),
) -> ItemCreateResponse:
    image_bytes: bytes | None = None
    image_mime: str | None = None
    normalized_url: str | None = None

    if payload.image_data_url:
        image_mime, image_bytes, normalized_url = parse_and_validate_image_data_url(
            payload.image_data_url
        )

    resolved_type: ItemType = "found" if str(payload.report_type or payload.type).lower() == "found" else "lost"
    return _create_item_pipeline(
        db=db,
        client=client,
        reporter=current_student,
        item_type=resolved_type,
        raw_title=payload.title,
        raw_description=payload.description,
        raw_zone=payload.zone,
        raw_timestamp=payload.timestamp,
        image_bytes=image_bytes,
        image_mime=image_mime,
        normalized_data_url=normalized_url,
    )


@app.post("/api/items/upload", response_model=ItemCreateResponse, status_code=status.HTTP_201_CREATED)
async def create_item_multipart(
    report_type: str | None = Form(default=None),
    type: str | None = Form(default=None),
    title: str = Form(...),
    description: str = Form(...),
    zone: str = Form(...),
    timestamp: str = Form(...),
    image: UploadFile | None = File(default=None),
    current_student: StudentProfile = Depends(get_current_student),
    db: Database = Depends(get_db),
    client: GeminiClientProtocol | None = Depends(get_gemini_client),
) -> ItemCreateResponse:
    raw_kind = (report_type or type or "").strip().lower()
    if raw_kind not in ("lost", "found"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="report_type must be either 'LOST' or 'FOUND'.",
        )
    resolved_type: ItemType = "found" if raw_kind == "found" else "lost"

    image_bytes: bytes | None = None
    image_mime: str | None = None
    normalized_url: str | None = None

    if image is not None:
        raw_bytes = await image.read()
        image_mime, image_bytes = validate_image_upload(raw_bytes, image.content_type or "")
        normalized_url = f"data:{image_mime};base64,{base64.b64encode(image_bytes).decode('ascii')}"

    return _create_item_pipeline(
        db=db,
        client=client,
        reporter=current_student,
        item_type=resolved_type,
        raw_title=title,
        raw_description=description,
        raw_zone=zone,
        raw_timestamp=timestamp,
        image_bytes=image_bytes,
        image_mime=image_mime,
        normalized_data_url=normalized_url,
    )


@app.post("/api/items/{item_id}/match")
def run_matcher(
    item_id: str,
    _student: StudentProfile = Depends(get_current_student),
    db: Database = Depends(get_db),
    client: GeminiClientProtocol | None = Depends(get_gemini_client),
) -> dict[str, Any]:
    item = db.items.find_one({"id": item_id})
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Item not found.")

    matches, rejected, summary, llm_calls, logs = _run_matcher_for_item(db, item, client)
    return {
        "matches": [m.model_dump() for m in matches],
        "rejected": rejected,
        "summary_reasoning": summary,
        "llm_calls_made": llm_calls,
        "logs": [log_doc_to_response(lg).model_dump() for lg in logs],
    }


@app.get("/api/matches", response_model=list[MatchResponse])
def list_matches(
    _student: StudentProfile = Depends(get_current_student),
    db: Database = Depends(get_db),
) -> list[MatchResponse]:
    rows = list(db.matches.find().sort("confidence_score", DESCENDING))
    return [match_doc_to_response(r) for r in rows]


@app.get("/api/logs", response_model=list[AgentLogResponse])
def list_logs(
    _student: StudentProfile = Depends(get_current_student),
    db: Database = Depends(get_db),
) -> list[AgentLogResponse]:
    rows = list(db.agent_logs.find().sort("id", DESCENDING).limit(100))
    return [log_doc_to_response(r) for r in rows]


@app.post("/api/verify/{item_id}/start", response_model=VerificationStartResponse)
def start_verification(
    item_id: str,
    current_student: StudentProfile = Depends(get_current_student),
    db: Database = Depends(get_db),
    client: GeminiClientProtocol | None = Depends(get_gemini_client),
) -> VerificationStartResponse:
    item = db.items.find_one({"id": item_id})
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Item not found.")
    if item["type"] != "found":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Ownership verification applies only to Found items.",
        )

    claimant_key = current_student.roll_number
    session = db.verification_sessions.find_one(
        {"item_id": item_id, "claimant_key": claimant_key}
    )

    if session is not None:
        history = _parse_history(session.get("history"))
        return VerificationStartResponse(
            session_id=str(session["id"]),
            item_id=item_id,
            outcome=session["outcome"],
            history=history,
            failed_attempts=int(session.get("failed_attempts", 0)),
            max_attempts=MAX_FAILED_ATTEMPTS,
            is_locked=bool(session.get("is_locked", False)),
        )

    hidden_clues = list(item.get("hidden_verification_clues") or [])
    while len(hidden_clues) < 3:
        hidden_clues.append(f"Specific {item['zone']} context or interior detail")

    agent3 = VerificationAgent(client)
    turn = agent3.evaluate_turn(
        redacted_summary=str(item["redacted_public_summary"]),
        zone=str(item["zone"]),
        hidden_clues=hidden_clues,
        history=[],
    )

    opening_msg = ChatMessage(
        sender="agent",
        text=turn.agent_message,
        timestamp=datetime.now(timezone.utc).isoformat(),
    )
    session_id = f"vs-{uuid.uuid4().hex[:12]}"
    session_doc: dict[str, Any] = {
        "id": session_id,
        "item_id": item_id,
        "claimant_key": claimant_key,
        "claimant_name": current_student.full_name,
        "history": [opening_msg.model_dump()],
        "clues_matched_count": 0,
        "failed_attempts": 0,
        "is_locked": False,
        "outcome": "ASKING",
        "updated_at": datetime.now(timezone.utc),
    }
    db.verification_sessions.insert_one(dict(session_doc))
    _add_log(
        db,
        agent="Agent 3 · Verification",
        action=f'Started blind verification for "{item["title"]}"',
        reasoning=turn.internal_reasoning,
        level="info",
    )

    return VerificationStartResponse(
        session_id=session_id,
        item_id=item_id,
        outcome="ASKING",
        history=[opening_msg],
        failed_attempts=0,
        max_attempts=MAX_FAILED_ATTEMPTS,
        is_locked=False,
    )


@app.post("/api/verify/{item_id}/submit", response_model=VerificationSubmitResponse)
def submit_verification(
    item_id: str,
    payload: VerificationSubmitRequest,
    current_student: StudentProfile = Depends(get_current_student),
    db: Database = Depends(get_db),
    client: GeminiClientProtocol | None = Depends(get_gemini_client),
) -> VerificationSubmitResponse:
    claimant_key = current_student.roll_number
    verify_rate_limiter.check_and_record(f"{claimant_key}:{item_id}")

    item = db.items.find_one({"id": item_id})
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Item not found.")

    answer_text = sanitize_text(payload.answer, max_length=1000)
    if not answer_text:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Verification answer cannot be empty.",
        )

    session: dict[str, Any] | None = None
    if payload.session_id:
        session = db.verification_sessions.find_one(
            {
                "id": payload.session_id,
                "item_id": item_id,
                "claimant_key": claimant_key,
            }
        )
    if session is None:
        session = db.verification_sessions.find_one(
            {"item_id": item_id, "claimant_key": claimant_key}
        )
    if session is None:
        session = {
            "id": f"vs-{uuid.uuid4().hex[:12]}",
            "item_id": item_id,
            "claimant_key": claimant_key,
            "claimant_name": current_student.full_name,
            "history": [],
            "clues_matched_count": 0,
            "failed_attempts": 0,
            "is_locked": False,
            "outcome": "ASKING",
            "updated_at": datetime.now(timezone.utc),
        }
        db.verification_sessions.insert_one(dict(session))

    if session.get("is_locked") or int(session.get("failed_attempts", 0)) >= MAX_FAILED_ATTEMPTS:
        db.verification_sessions.update_one(
            {"id": session["id"]},
            {"$set": {"is_locked": True, "outcome": "LOCKED"}},
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Verification locked after 2 failed attempts.",
        )

    if session.get("outcome") == "VERIFIED" and item.get("recovery_pin"):
        history = _parse_history(session.get("history"))
        return VerificationSubmitResponse(
            session_id=str(session["id"]),
            item_id=item_id,
            outcome="VERIFIED",
            agent_message=f"Ownership already verified. Recovery PIN: {item['recovery_pin']}",
            clues_matched_count=int(session.get("clues_matched_count", 0)),
            failed_attempts=int(session.get("failed_attempts", 0)),
            max_attempts=MAX_FAILED_ATTEMPTS,
            is_locked=False,
            history=history,
            recovery_pin=item.get("recovery_pin"),
            recovery_qr_data_url=item.get("recovery_qr_data_url"),
            pickup_location=item.get("pickup_location"),
            unblurred_image_data_url=item.get("image_data_url"),
        )

    history = _parse_history(session.get("history"))
    history.append(
        ChatMessage(
            sender="user",
            text=answer_text,
            timestamp=datetime.now(timezone.utc).isoformat(),
        )
    )

    hidden_clues = list(item.get("hidden_verification_clues") or [])
    while len(hidden_clues) < 3:
        hidden_clues.append(f"Specific {item['zone']} context or interior detail")

    agent3 = VerificationAgent(client)
    turn = agent3.evaluate_turn(
        redacted_summary=str(item["redacted_public_summary"]),
        zone=str(item["zone"]),
        hidden_clues=hidden_clues,
        history=history,
    )

    if turn.outcome == "VERIFIED":
        history.append(
            ChatMessage(
                sender="agent",
                text=turn.agent_message,
                timestamp=datetime.now(timezone.utc).isoformat(),
            )
        )
        coordinator = CoordinatorAgent()
        recovery = coordinator.issue_recovery_pass(
            str(item["id"]),
            str(item["title"]),
            str(item["zone"]),
            recipient_email=current_student.email,
        )

        db.items.update_one(
            {"id": item_id},
            {
                "$set": {
                    "status": "verified",
                    "recovery_pin": recovery.recovery_pin,
                    "recovery_qr_data_url": recovery.recovery_qr_data_url,
                    "pickup_location": recovery.pickup_location,
                }
            },
        )
        db.verification_sessions.update_one(
            {"id": session["id"]},
            {
                "$set": {
                    "outcome": "VERIFIED",
                    "clues_matched_count": turn.clues_matched_count,
                    "history": [m.model_dump() for m in history],
                    "updated_at": datetime.now(timezone.utc),
                }
            },
        )

        _add_log(
            db,
            agent="Agent 3 · Verification",
            action=f"Ownership VERIFIED ({turn.clues_matched_count}/3 clues)",
            reasoning=turn.internal_reasoning,
            level="success",
        )
        _add_log(
            db,
            agent="Agent 4 · Coordinator",
            action=f'Issued 6-digit Recovery Pass & unblurred "{item["title"]}"',
            reasoning=(
                f"Updated status to verified. Scheduled handoff at {recovery.pickup_location}. "
                "Dispatched simulated Email & WhatsApp recovery notifications."
            ),
            level="success",
            metadata_text="Notifications: Email + WhatsApp logged (PIN sealed)",
        )

        return VerificationSubmitResponse(
            session_id=str(session["id"]),
            item_id=item_id,
            outcome="VERIFIED",
            agent_message=turn.agent_message,
            clues_matched_count=turn.clues_matched_count,
            failed_attempts=int(session.get("failed_attempts", 0)),
            max_attempts=MAX_FAILED_ATTEMPTS,
            is_locked=False,
            history=history,
            recovery_pin=recovery.recovery_pin,
            recovery_qr_data_url=recovery.recovery_qr_data_url,
            pickup_location=recovery.pickup_location,
            unblurred_image_data_url=item.get("image_data_url"),
            notifications=recovery.notifications,
        )

    failed_attempts = int(session.get("failed_attempts", 0))
    is_failed_turn = turn.outcome == "REJECTED" or turn.clues_matched_count == 0
    if is_failed_turn:
        failed_attempts += 1

    if failed_attempts >= MAX_FAILED_ATTEMPTS:
        lock_msg = (
            "Verification locked after 2 failed attempts to protect item security. "
            "Please contact the campus Security Desk in person."
        )
        history.append(
            ChatMessage(
                sender="agent",
                text=lock_msg,
                timestamp=datetime.now(timezone.utc).isoformat(),
            )
        )
        db.verification_sessions.update_one(
            {"id": session["id"]},
            {
                "$set": {
                    "failed_attempts": failed_attempts,
                    "is_locked": True,
                    "outcome": "LOCKED",
                    "clues_matched_count": turn.clues_matched_count,
                    "history": [m.model_dump() for m in history],
                    "updated_at": datetime.now(timezone.utc),
                }
            },
        )
        _add_log(
            db,
            agent="Agent 3 · Verification",
            action=f'Locked verification for "{item["title"]}" (2/2 failed attempts)',
            reasoning="Brute-force protection triggered after 2 failed verification attempts.",
            level="warning",
        )
        return VerificationSubmitResponse(
            session_id=str(session["id"]),
            item_id=item_id,
            outcome="LOCKED",
            agent_message=lock_msg,
            clues_matched_count=turn.clues_matched_count,
            failed_attempts=failed_attempts,
            max_attempts=MAX_FAILED_ATTEMPTS,
            is_locked=True,
            history=history,
        )

    history.append(
        ChatMessage(
            sender="agent",
            text=turn.agent_message,
            timestamp=datetime.now(timezone.utc).isoformat(),
        )
    )
    db.verification_sessions.update_one(
        {"id": session["id"]},
        {
            "$set": {
                "failed_attempts": failed_attempts,
                "outcome": "ASKING",
                "clues_matched_count": turn.clues_matched_count,
                "history": [m.model_dump() for m in history],
                "updated_at": datetime.now(timezone.utc),
            }
        },
    )
    _add_log(
        db,
        agent="Agent 3 · Verification",
        action=f"ASKING ({turn.clues_matched_count}/3 clues matched)",
        reasoning=turn.internal_reasoning,
        level="warning" if is_failed_turn else "info",
    )

    return VerificationSubmitResponse(
        session_id=str(session["id"]),
        item_id=item_id,
        outcome="ASKING",
        agent_message=turn.agent_message,
        clues_matched_count=turn.clues_matched_count,
        failed_attempts=failed_attempts,
        max_attempts=MAX_FAILED_ATTEMPTS,
        is_locked=False,
        history=history,
    )


@app.post("/api/items/{item_id}/recover", response_model=PublicItemResponse)
def mark_item_recovered(
    item_id: str,
    current_student: StudentProfile = Depends(get_current_student),
    db: Database = Depends(get_db),
) -> PublicItemResponse:
    """Confirm physical handoff at desk, transitioning verified -> recovered."""
    item = db.items.find_one({"id": item_id})
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Item not found.")
    if str(item.get("status", "")).lower() not in ("verified", "recovered"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Item must pass ownership verification before marking recovered.",
        )

    is_verified_claimant = (
        db.verification_sessions.find_one(
            {
                "item_id": item_id,
                "claimant_key": current_student.roll_number,
                "outcome": "VERIFIED",
            }
        )
        is not None
    )
    is_reporter = item.get("reporter_roll_number") == current_student.roll_number
    if not (is_verified_claimant or is_reporter):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the verified claimant or reporting student can confirm item handoff.",
        )

    db.items.update_one({"id": item_id}, {"$set": {"status": "recovered"}})
    _add_log(
        db,
        agent="Agent 4 · Coordinator",
        action=f'Confirmed physical handoff for "{item["title"]}"',
        reasoning="Claimant presented valid Recovery PIN/QR at campus desk; status updated to recovered.",
        level="success",
    )
    updated = db.items.find_one({"id": item_id}, {"_id": 0}) or item
    return item_doc_to_public(updated)
