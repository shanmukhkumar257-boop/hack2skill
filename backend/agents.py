from __future__ import annotations

import base64
import hashlib
import io
import json
import logging
import re
import secrets
import traceback
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Protocol

import numpy as np
import qrcode
from google.genai import types

from .models import (
    Agent1ExtractionResult,
    ChatMessage,
    SimulatedNotification,
)
from .security import redact_pii

logger = logging.getLogger("findback.agents")

GENERATION_MODEL = "gemini-2.5-flash"
EMBEDDING_MODEL = "text-embedding-004"
FALLBACK_EMBEDDING_MODELS = ("text-embedding-004", "gemini-embedding-001")

_KNOWN_COLORS = (
    "black",
    "white",
    "blue",
    "navy",
    "red",
    "green",
    "yellow",
    "grey",
    "gray",
    "silver",
    "gold",
    "brown",
    "pink",
    "purple",
    "orange",
    "clear",
)
_KNOWN_BRANDS = (
    "apple",
    "samsung",
    "dell",
    "hp",
    "lenovo",
    "asus",
    "sony",
    "casio",
    "targus",
    "nike",
    "adidas",
    "fossil",
    "jbl",
    "bose",
    "logitech",
    "hydroflask",
    "wildcraft",
    "puma",
)
_CATEGORY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "Laptop Bag / Backpack": ("backpack", "bag", "rucksack", "satchel", "sleeve"),
    "Scientific Calculator": ("calculator", "fx-991", "classwiz"),
    "ID Card & Lanyard": ("id card", "student id", "lanyard", "badge"),
    "Wallet / Purse": ("wallet", "purse", "cardholder"),
    "Mobile Phone": ("phone", "iphone", "galaxy", "pixel", "oneplus", "smartphone"),
    "Keys / Keychain": ("key", "keys", "keychain"),
    "Headphones / Earbuds": ("earbuds", "airpods", "headphones", "earphones"),
    "Water Bottle": ("bottle", "flask", "thermos"),
    "Notebook / Textbook": ("notebook", "book", "textbook", "binder", "folder"),
}

# Campus zone graph hop distances
ZONE_DIST: dict[str, dict[str, int]] = {
    "Main Library": {
        "Main Library": 0,
        "Lecture Block A": 1,
        "Admin Block": 1,
        "Cafeteria": 2,
        "Sports Complex": 3,
    },
    "Lecture Block A": {
        "Lecture Block A": 0,
        "Main Library": 1,
        "Cafeteria": 1,
        "Admin Block": 2,
        "Sports Complex": 2,
    },
    "Cafeteria": {
        "Cafeteria": 0,
        "Lecture Block A": 1,
        "Sports Complex": 1,
        "Main Library": 2,
        "Admin Block": 2,
    },
    "Sports Complex": {
        "Sports Complex": 0,
        "Cafeteria": 1,
        "Lecture Block A": 2,
        "Main Library": 3,
        "Admin Block": 3,
    },
    "Admin Block": {
        "Admin Block": 0,
        "Main Library": 1,
        "Lecture Block A": 2,
        "Cafeteria": 2,
        "Sports Complex": 3,
    },
}


class GeminiClientProtocol(Protocol):
    """Minimal protocol satisfied by google.genai.Client and test doubles."""

    @property
    def models(self) -> Any: ...


def get_zone_proximity(zone_a: str, zone_b: str) -> tuple[float, str]:
    """Return (proximity_decay_score in [0.2, 1.0], human_readable_label)."""
    step = ZONE_DIST.get(zone_a, {}).get(zone_b)
    if step is None:
        return (0.25, "Campus-wide (Unknown distance)")
    if step == 0:
        return (1.0, "Same Zone (0m)")
    if step == 1:
        return (0.85, "Adjacent (~2 min walk)")
    if step == 2:
        return (0.55, "Nearby (~5 min walk)")
    return (0.30, "Far (~10+ min walk)")


def parse_iso_timestamp(ts: str) -> datetime:
    """Parse an ISO-8601 / datetime-local string into a UTC-normalized datetime."""
    cleaned = ts.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    dt = datetime.fromisoformat(cleaned)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def cosine_similarity(vec_a: list[float] | None, vec_b: list[float] | None) -> float:
    """Compute cosine similarity in [0.0, 1.0] using NumPy."""
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    a = np.asarray(vec_a, dtype=np.float32)
    b = np.asarray(vec_b, dtype=np.float32)
    norm_a = float(np.linalg.norm(a))
    norm_b = float(np.linalg.norm(b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    sim = float(np.dot(a, b) / (norm_a * norm_b))
    return max(0.0, min(1.0, sim))


def _tokenize(text: str) -> list[str]:
    return [tok for tok in re.findall(r"[a-z0-9]{2,}", text.lower()) if tok]


def _deterministic_text_embedding(text: str, dims: int = 64) -> list[float]:
    """Deterministic bag-of-words hashed unit vector fallback when remote embeddings fail."""
    vec = np.zeros(dims, dtype=np.float32)
    for tok in _tokenize(text):
        digest = hashlib.sha256(tok.encode("utf-8")).digest()
        idx = int.from_bytes(digest[:2], "big") % dims
        sign = 1.0 if (digest[2] & 1) == 0 else -1.0
        vec[idx] += sign
    norm = float(np.linalg.norm(vec))
    if norm == 0.0:
        vec[0] = 1.0
        return vec.tolist()
    return [round(float(x / norm), 6) for x in vec]


def build_embedding_text(
    title: str,
    category: str,
    brand_or_model: str,
    colors: list[str],
    marks: list[str],
    summary: str,
) -> str:
    """Build deterministic semantic string for embedding generation."""
    return (
        f"Title: {title} | Category: {category} | Brand: {brand_or_model} | "
        f"Colors: {', '.join(colors)} | Marks: {', '.join(marks)} | Summary: {summary}"
    )


def _deterministic_intake_fallback(
    report_type: str,
    title: str,
    description: str,
    zone: str,
) -> Agent1ExtractionResult:
    """Extract structured attributes deterministically if Gemini API is unavailable."""
    combined = f"{title} {description}".lower()

    category = "Personal Item"
    for cat_name, keywords in _CATEGORY_KEYWORDS.items():
        if any(kw in combined for kw in keywords):
            category = cat_name
            break

    colors = [c.capitalize() for c in _KNOWN_COLORS if re.search(rf"\b{re.escape(c)}\b", combined)]
    if not colors:
        colors = ["Unspecified"]

    brand = "Unknown"
    for candidate_brand in _KNOWN_BRANDS:
        if re.search(rf"\b{re.escape(candidate_brand)}\b", combined):
            brand = candidate_brand.capitalize()
            break

    safe_title = redact_pii(title)
    safe_desc = redact_pii(description)
    sentences = [s.strip() for s in re.split(r"[.;\n]+", safe_desc) if len(s.strip()) > 6]
    marks = sentences[:2] if sentences else [f"Reported in {zone}"]

    clues = [s[:160] for s in sentences[:3]]
    while len(clues) < 3:
        clues.append(f"Specific {zone} drop-off context or interior detail of {safe_title}")

    summary = f"{safe_title} ({report_type} in {zone}). {safe_desc[:240]}"
    return Agent1ExtractionResult(
        item_category=category,
        primary_colors=colors[:4],
        brand_or_model=brand,
        distinctive_marks=marks,
        hidden_verification_clues=clues[:3],
        redacted_public_summary=redact_pii(summary),
        agent_reasoning="Extracted structured attributes and redacted personal details using deterministic fallback.",
    )


class IntakeVisionAgent:
    """Agent 1: Multimodal extraction, PII redaction, clue sealing, and embedding."""

    def __init__(self, client: GeminiClientProtocol | None) -> None:
        self.client = client

    def embed_text(self, text: str) -> list[float]:
        """Generate semantic embedding once for the item, with model & deterministic fallbacks."""
        if self.client is None:
            return _deterministic_text_embedding(text)

        for model_name in FALLBACK_EMBEDDING_MODELS:
            try:
                resp = self.client.models.embed_content(
                    model=model_name,
                    contents=text,
                )
                embeddings = getattr(resp, "embeddings", None) or []
                if embeddings:
                    values = getattr(embeddings[0], "values", None)
                    if values:
                        return [float(v) for v in values]
            except Exception as exc:
                logger.warning(
                    "Embedding model '%s' failed (%s); trying fallback.\n%s",
                    model_name,
                    exc,
                    traceback.format_exc(),
                )

        return _deterministic_text_embedding(text)

    def analyze(
        self,
        report_type: str,
        title: str,
        description: str,
        zone: str,
        timestamp: str,
        image_bytes: bytes | None = None,
        image_mime: str | None = None,
    ) -> tuple[Agent1ExtractionResult, list[float]]:
        extraction: Agent1ExtractionResult | None = None

        if self.client is not None:
            prompt = (
                "You are Agent 1 (Intake & Vision Agent) for FindBack AI.\n"
                f"Analyze this {report_type.upper()} report.\n"
                f"Title: {title}\n"
                f"Zone: {zone} | Timestamp: {timestamp}\n"
                f'Description: "{description}"\n'
                "Extract structured JSON with:\n"
                "- item_category: concise category\n"
                "- primary_colors: list of colors\n"
                "- brand_or_model: brand/model or 'Unknown'\n"
                "- distinctive_marks: visible non-secret marks\n"
                "- hidden_verification_clues: EXACTLY 3 private details only the true owner would know\n"
                "- redacted_public_summary: safe summary with ALL roll numbers, ID numbers, phone numbers, "
                "emails, and card digits replaced with [REDACTED]\n"
                "- agent_reasoning: concise explanation of extraction and PII redaction"
            )

            parts: list[Any] = [types.Part.from_text(text=prompt)]
            if image_bytes and image_mime:
                parts.append(types.Part.from_bytes(data=image_bytes, mime_type=image_mime))

            response_schema = {
                "type": "OBJECT",
                "properties": {
                    "item_category": {"type": "STRING"},
                    "primary_colors": {"type": "ARRAY", "items": {"type": "STRING"}},
                    "brand_or_model": {"type": "STRING"},
                    "distinctive_marks": {"type": "ARRAY", "items": {"type": "STRING"}},
                    "hidden_verification_clues": {"type": "ARRAY", "items": {"type": "STRING"}},
                    "redacted_public_summary": {"type": "STRING"},
                    "agent_reasoning": {"type": "STRING"},
                },
                "required": [
                    "item_category",
                    "primary_colors",
                    "brand_or_model",
                    "distinctive_marks",
                    "hidden_verification_clues",
                    "redacted_public_summary",
                    "agent_reasoning",
                ],
            }

            try:
                resp = self.client.models.generate_content(
                    model=GENERATION_MODEL,
                    contents=[types.Content(role="user", parts=parts)],
                    config=types.GenerateContentConfig(
                        temperature=0.2,
                        response_mime_type="application/json",
                        response_schema=response_schema,
                    ),
                )
                raw_text = getattr(resp, "text", None) or ""
                if not raw_text.strip():
                    raise ValueError("Gemini returned empty response text.")
                raw_json = json.loads(raw_text)
                clues = [
                    str(c).strip()
                    for c in (raw_json.get("hidden_verification_clues") or [])
                    if str(c).strip()
                ][:3]
                while len(clues) < 3:
                    clues.append(f"Specific {zone} context or interior item detail")

                safe_summary = redact_pii(str(raw_json.get("redacted_public_summary") or title))
                safe_marks = [redact_pii(str(m)) for m in (raw_json.get("distinctive_marks") or [])]

                extraction = Agent1ExtractionResult(
                    item_category=str(raw_json.get("item_category") or "General Item"),
                    primary_colors=[str(c) for c in (raw_json.get("primary_colors") or ["Unspecified"])],
                    brand_or_model=str(raw_json.get("brand_or_model") or "Unknown"),
                    distinctive_marks=safe_marks,
                    hidden_verification_clues=clues,
                    redacted_public_summary=safe_summary,
                    agent_reasoning=redact_pii(
                        str(raw_json.get("agent_reasoning") or "Extracted structured attributes.")
                    ),
                )
            except Exception as exc:
                logger.error(
                    "Agent 1 Gemini extraction failed (%s); falling back to deterministic extraction.\n%s",
                    exc,
                    traceback.format_exc(),
                )

        if extraction is None:
            extraction = _deterministic_intake_fallback(report_type, title, description, zone)

        embed_input = build_embedding_text(
            title=redact_pii(title),
            category=extraction.item_category,
            brand_or_model=extraction.brand_or_model,
            colors=extraction.primary_colors,
            marks=extraction.distinctive_marks,
            summary=extraction.redacted_public_summary,
        )
        embedding = self.embed_text(embed_input)
        return extraction, embedding


@dataclass
class MatchCandidateInput:
    id: str
    type: str
    title: str
    zone: str
    timestamp: str
    item_category: str
    primary_colors: list[str]
    brand_or_model: str
    distinctive_marks: list[str]
    redacted_public_summary: str
    embedding: list[float] | None


@dataclass
class ScoredMatchResult:
    lost_item_id: str
    found_item_id: str
    confidence_score: int
    vector_similarity: float
    zone_proximity_score: float
    zone_proximity_label: str
    causal_time_valid: bool
    matching_attributes: list[str]
    reasoning: str


@dataclass
class RejectedCandidateResult:
    lost_item_id: str
    found_item_id: str
    reason: str
    causal_time_valid: bool


@dataclass
class MatcherBatchOutput:
    matches: list[ScoredMatchResult]
    rejected: list[RejectedCandidateResult]
    summary_reasoning: str
    llm_calls_made: int


class MatcherAgent:
    """Agent 2: Hybrid cosine similarity + zone decay + causal timestamp validation + top-3 LLM ranker."""

    TOP_K_LLM_CANDIDATES = 3

    def __init__(self, client: GeminiClientProtocol | None) -> None:
        self.client = client

    def _deterministic_match_fallback(
        self,
        target: MatchCandidateInput,
        top_candidates: list[
            tuple[float, float, float, str, MatchCandidateInput, MatchCandidateInput, MatchCandidateInput]
        ],
        rejected: list[RejectedCandidateResult],
    ) -> MatcherBatchOutput:
        target_tokens = set(
            _tokenize(
                f"{target.title} {target.item_category} {target.brand_or_model} "
                f"{' '.join(target.primary_colors)} {target.redacted_public_summary}"
            )
        )
        matches: list[ScoredMatchResult] = []
        for hybrid_pre, vec_sim, zone_score, zone_label, cand, lost, found in top_candidates:
            cand_tokens = set(
                _tokenize(
                    f"{cand.title} {cand.item_category} {cand.brand_or_model} "
                    f"{' '.join(cand.primary_colors)} {cand.redacted_public_summary}"
                )
            )
            overlap = target_tokens & cand_tokens
            union = target_tokens | cand_tokens
            jaccard = (len(overlap) / len(union)) if union else 0.0
            cat_bonus = 0.25 if target.item_category.lower() == cand.item_category.lower() else 0.0
            score = int(round(min(100.0, (0.45 * vec_sim + 0.25 * zone_score + 0.30 * jaccard + cat_bonus) * 100.0)))
            if score < 40:
                continue
            matches.append(
                ScoredMatchResult(
                    lost_item_id=lost.id,
                    found_item_id=found.id,
                    confidence_score=score,
                    vector_similarity=vec_sim,
                    zone_proximity_score=zone_score,
                    zone_proximity_label=zone_label,
                    causal_time_valid=True,
                    matching_attributes=sorted(list(overlap))[:4] or [cand.item_category, zone_label],
                    reasoning=f"Matched on item details and location ({zone_label}) with valid timeline.",
                )
            )
        matches.sort(key=lambda item: item.confidence_score, reverse=True)
        return MatcherBatchOutput(
            matches=matches,
            rejected=rejected,
            summary_reasoning="Scored top candidates using vector similarity, keyword overlap, and zone proximity.",
            llm_calls_made=0,
        )

    def find_matches(
        self,
        target: MatchCandidateInput,
        opposite_items: list[MatchCandidateInput],
    ) -> MatcherBatchOutput:
        rejected: list[RejectedCandidateResult] = []
        pre_scored: list[
            tuple[float, float, float, str, MatchCandidateInput, MatchCandidateInput, MatchCandidateInput]
        ] = []

        for cand in opposite_items:
            lost = target if target.type == "lost" else cand
            found = target if target.type == "found" else cand

            try:
                lost_dt = parse_iso_timestamp(lost.timestamp)
                found_dt = parse_iso_timestamp(found.timestamp)
                causal_valid = found_dt >= lost_dt
            except ValueError:
                causal_valid = False

            if not causal_valid:
                rejected.append(
                    RejectedCandidateResult(
                        lost_item_id=lost.id,
                        found_item_id=found.id,
                        reason=(
                            f"Causal timestamp violation: found timestamp ({found.timestamp}) "
                            f"precedes lost timestamp ({lost.timestamp})."
                        ),
                        causal_time_valid=False,
                    )
                )
                continue

            vec_sim = cosine_similarity(target.embedding, cand.embedding)
            zone_score, zone_label = get_zone_proximity(lost.zone, found.zone)
            hybrid_pre = 0.75 * vec_sim + 0.25 * zone_score
            pre_scored.append((hybrid_pre, vec_sim, zone_score, zone_label, cand, lost, found))

        if not pre_scored:
            return MatcherBatchOutput(
                matches=[],
                rejected=rejected,
                summary_reasoning=(
                    "No causally valid candidates available after timestamp & pre-filtering."
                ),
                llm_calls_made=0,
            )

        pre_scored.sort(key=lambda row: row[0], reverse=True)
        top_candidates = pre_scored[: self.TOP_K_LLM_CANDIDATES]

        if self.client is None:
            return self._deterministic_match_fallback(target, top_candidates, rejected)

        candidate_payload = [
            {
                "candidate_item_id": cand.id,
                "title": cand.title,
                "zone": cand.zone,
                "timestamp": cand.timestamp,
                "zone_proximity": zone_label,
                "vector_similarity": round(vec_sim, 4),
                "zone_proximity_score": round(zone_score, 4),
                "found_after_lost": True,
                "extraction": {
                    "item_category": cand.item_category,
                    "primary_colors": cand.primary_colors,
                    "brand_or_model": cand.brand_or_model,
                    "distinctive_marks": cand.distinctive_marks,
                    "redacted_public_summary": cand.redacted_public_summary,
                },
            }
            for (_, vec_sim, zone_score, zone_label, cand, _, _) in top_candidates
        ]

        target_payload = {
            "id": target.id,
            "type": target.type,
            "title": target.title,
            "zone": target.zone,
            "timestamp": target.timestamp,
            "extraction": {
                "item_category": target.item_category,
                "primary_colors": target.primary_colors,
                "brand_or_model": target.brand_or_model,
                "distinctive_marks": target.distinctive_marks,
                "redacted_public_summary": target.redacted_public_summary,
            },
        }

        prompt = (
            "You are Agent 2 (Matcher Agent) for FindBack AI.\n"
            "Compare TARGET against the pre-filtered top-3 causally valid CANDIDATES.\n"
            "Return matches with confidence_score >= 40 (0-100 integer).\n"
            f"TARGET: {json.dumps(target_payload)}\n"
            f"CANDIDATES: {json.dumps(candidate_payload)}"
        )

        response_schema = {
            "type": "OBJECT",
            "properties": {
                "summary_reasoning": {"type": "STRING"},
                "matches": {
                    "type": "ARRAY",
                    "items": {
                        "type": "OBJECT",
                        "properties": {
                            "candidate_item_id": {"type": "STRING"},
                            "confidence_score": {"type": "INTEGER"},
                            "matching_attributes": {"type": "ARRAY", "items": {"type": "STRING"}},
                            "reasoning": {"type": "STRING"},
                        },
                        "required": [
                            "candidate_item_id",
                            "confidence_score",
                            "matching_attributes",
                            "reasoning",
                        ],
                    },
                },
            },
            "required": ["summary_reasoning", "matches"],
        }

        try:
            resp = self.client.models.generate_content(
                model=GENERATION_MODEL,
                contents=[types.Content(role="user", parts=[types.Part.from_text(text=prompt)])],
                config=types.GenerateContentConfig(
                    temperature=0.15,
                    response_mime_type="application/json",
                    response_schema=response_schema,
                ),
            )
            raw_text = getattr(resp, "text", None) or ""
            if not raw_text.strip():
                raise ValueError("Gemini matcher returned empty text.")
            parsed = json.loads(raw_text)
        except Exception as exc:
            logger.error(
                "Agent 2 Gemini matcher failed (%s); falling back to keyword/vector scoring.\n%s",
                exc,
                traceback.format_exc(),
            )
            return self._deterministic_match_fallback(target, top_candidates, rejected)

        top_by_id = {
            cand.id: (hybrid_pre, vec_sim, zone_score, zone_label, lost, found)
            for (hybrid_pre, vec_sim, zone_score, zone_label, cand, lost, found) in top_candidates
        }

        final_matches: list[ScoredMatchResult] = []
        for m in parsed.get("matches") or []:
            cid = m.get("candidate_item_id")
            if cid not in top_by_id:
                continue
            hybrid_pre, vec_sim, zone_score, zone_label, lost, found = top_by_id[cid]
            llm_score = int(m.get("confidence_score", 0))
            blended = int(round(0.70 * llm_score + 0.30 * (hybrid_pre * 100.0)))
            final_score = max(0, min(100, max(llm_score, blended) if llm_score >= 70 else blended))
            if final_score < 40:
                continue

            final_matches.append(
                ScoredMatchResult(
                    lost_item_id=lost.id,
                    found_item_id=found.id,
                    confidence_score=final_score,
                    vector_similarity=vec_sim,
                    zone_proximity_score=zone_score,
                    zone_proximity_label=zone_label,
                    causal_time_valid=True,
                    matching_attributes=[str(a) for a in (m.get("matching_attributes") or [])],
                    reasoning=str(m.get("reasoning") or "Semantic and spatial match verified."),
                )
            )

        final_matches.sort(key=lambda item: item.confidence_score, reverse=True)
        return MatcherBatchOutput(
            matches=final_matches,
            rejected=rejected,
            summary_reasoning=str(parsed.get("summary_reasoning") or "Pre-filtered top-3 candidates scored."),
            llm_calls_made=1,
        )


@dataclass
class VerificationTurnResult:
    outcome: str  # ASKING | VERIFIED | REJECTED
    agent_message: str
    clues_matched_count: int
    internal_reasoning: str


class VerificationAgent:
    """Agent 3: Multi-turn blind ownership verification without leaking sealed clues."""

    def __init__(self, client: GeminiClientProtocol | None) -> None:
        self.client = client

    def _deterministic_verification_fallback(
        self,
        hidden_clues: list[str],
        history: list[ChatMessage],
    ) -> VerificationTurnResult:
        user_msgs = [h.text for h in history if h.sender == "user"]
        if not user_msgs:
            return VerificationTurnResult(
                outcome="ASKING",
                agent_message=(
                    "To verify ownership, please describe two specific details only the owner "
                    "would know (such as keychains, stickers, scratches, or items kept inside)."
                ),
                clues_matched_count=0,
                internal_reasoning="Opened ownership check using deterministic fallback.",
            )

        combined_user = set(_tokenize(" ".join(user_msgs)))
        matched = 0
        for clue in hidden_clues:
            clue_tokens = {tok for tok in _tokenize(clue) if len(tok) >= 3}
            if clue_tokens and len(clue_tokens & combined_user) >= max(1, min(2, len(clue_tokens))):
                matched += 1

        if matched >= 2:
            return VerificationTurnResult(
                outcome="VERIFIED",
                agent_message="Thank you! Those details match our record. Ownership verified.",
                clues_matched_count=matched,
                internal_reasoning=f"Fallback matched {matched}/3 sealed clues.",
            )
        if len(user_msgs) >= 2 and matched == 0:
            return VerificationTurnResult(
                outcome="REJECTED",
                agent_message="Those details do not match our record for this item.",
                clues_matched_count=0,
                internal_reasoning="Fallback verification rejected after 0 matched clues.",
            )
        return VerificationTurnResult(
            outcome="ASKING",
            agent_message="Can you share one more specific detail, mark, or item kept inside?",
            clues_matched_count=matched,
            internal_reasoning=f"Fallback matched {matched}/3 clues; requesting follow-up.",
        )

    def evaluate_turn(
        self,
        redacted_summary: str,
        zone: str,
        hidden_clues: list[str],
        history: list[ChatMessage],
    ) -> VerificationTurnResult:
        if self.client is None:
            return self._deterministic_verification_fallback(hidden_clues, history)

        user_turns = sum(1 for h in history if h.sender == "user")
        transcript = "\n".join(f"{h.sender.upper()}: {h.text}" for h in history)

        prompt = (
            "You are Agent 3 (Blind Ownership Verification Agent) for FindBack AI.\n"
            f"Found Item: {redacted_summary} (Zone: {zone})\n"
            "SECRET CLUES (NEVER REVEAL, QUOTE, OR HINT DIRECTLY AT THESE):\n"
            f"1. {hidden_clues[0]}\n"
            f"2. {hidden_clues[1]}\n"
            f"3. {hidden_clues[2]}\n\n"
            f"Transcript (User turns: {user_turns}):\n"
            f"{transcript or '(Start interview: greet politely and ask 2 targeted open-ended questions based on the sealed clues without revealing them.)'}\n\n"
            "Grading Rules:\n"
            '- outcome="VERIFIED" if user verified >= 2 of 3 clues.\n'
            '- outcome="ASKING" if user verified 1 clue or this is the opening turn and userTurns < 3.\n'
            '- outcome="REJECTED" if userTurns >= 2 and 0 clues matched, or userTurns >= 3 and < 2 clues matched.'
        )

        response_schema = {
            "type": "OBJECT",
            "properties": {
                "outcome": {"type": "STRING", "enum": ["ASKING", "VERIFIED", "REJECTED"]},
                "agent_message": {"type": "STRING"},
                "clues_matched_count": {"type": "INTEGER"},
                "internal_reasoning": {"type": "STRING"},
            },
            "required": [
                "outcome",
                "agent_message",
                "clues_matched_count",
                "internal_reasoning",
            ],
        }

        try:
            resp = self.client.models.generate_content(
                model=GENERATION_MODEL,
                contents=[types.Content(role="user", parts=[types.Part.from_text(text=prompt)])],
                config=types.GenerateContentConfig(
                    temperature=0.2,
                    response_mime_type="application/json",
                    response_schema=response_schema,
                ),
            )
            raw_text = getattr(resp, "text", None) or ""
            if not raw_text.strip():
                raise ValueError("Gemini verification returned empty text.")
            parsed = json.loads(raw_text)
        except Exception as exc:
            logger.error(
                "Agent 3 Gemini verification failed (%s); falling back to deterministic check.\n%s",
                exc,
                traceback.format_exc(),
            )
            return self._deterministic_verification_fallback(hidden_clues, history)

        msg = str(
            parsed.get("agent_message")
            or "Please describe distinguishing hidden details of this item."
        )

        # Defensive check: never echo verbatim secret clues back to claimant
        for clue in hidden_clues:
            if len(clue) > 8 and clue.lower() in msg.lower():
                msg = (
                    "Please describe the specific hidden marks, interior contents, "
                    "or accessories only the true owner would know."
                )
                break

        return VerificationTurnResult(
            outcome=str(parsed.get("outcome") or "ASKING"),
            agent_message=msg,
            clues_matched_count=int(parsed.get("clues_matched_count") or 0),
            internal_reasoning=str(parsed.get("internal_reasoning") or "Evaluated claimant response."),
        )


@dataclass
class CoordinatorRecoveryPass:
    recovery_pin: str
    recovery_qr_data_url: str
    pickup_location: str
    notifications: list[SimulatedNotification]


class CoordinatorAgent:
    """Agent 4: Issues 6-digit PIN + QR code, unblurs item, and logs Email/WhatsApp alerts."""

    def issue_recovery_pass(
        self,
        item_id: str,
        item_title: str,
        zone: str,
        recipient_email: str = "verified-owner@campus.edu",
    ) -> CoordinatorRecoveryPass:
        pin = f"{secrets.randbelow(900000) + 100000:06d}"
        pickup_location = f"{zone} Security & Lost-and-Found Desk"
        qr_payload = json.dumps(
            {
                "platform": "FindBackAI",
                "item_id": item_id,
                "pin": pin,
                "pickup": pickup_location,
            },
            separators=(",", ":"),
        )

        qr = qrcode.QRCode(version=1, box_size=6, border=2)
        qr.add_data(qr_payload)
        qr.make(fit=True)
        img = qr.make_image(fill_color="#0f172a", back_color="#ffffff")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        qr_b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        qr_data_url = f"data:image/png;base64,{qr_b64}"

        now_iso = datetime.now(timezone.utc).isoformat()
        notifications = [
            SimulatedNotification(
                channel="Email",
                recipient=recipient_email,
                message=(
                    f"[FindBack] Ownership verified for '{item_title}'. "
                    f"Present Recovery PIN {pin} or QR Pass at {pickup_location}."
                ),
                sent_at=now_iso,
            ),
            SimulatedNotification(
                channel="WhatsApp",
                recipient="+1-555-CAMPUS",
                message=(
                    f"FindBack Pass Ready: Item '{item_title}' verified! "
                    f"PIN: {pin} | Desk: {pickup_location}."
                ),
                sent_at=now_iso,
            ),
        ]

        return CoordinatorRecoveryPass(
            recovery_pin=pin,
            recovery_qr_data_url=qr_data_url,
            pickup_location=pickup_location,
            notifications=notifications,
        )
