from __future__ import annotations

import base64
import binascii
import io
import re
import time
from collections import defaultdict, deque
from threading import Lock

from fastapi import HTTPException, status
from PIL import Image, ImageFilter

ALLOWED_IMAGE_MIMES = {"image/jpeg", "image/png", "image/webp"}
MAX_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MB

# Regex patterns for deterministic PII redaction fallback
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(
    r"(?<!\w)(?:\+?\d{1,3}[\s.-]?)?(?:\(?\d{3,4}\)?[\s.-]?)?\d{3,4}[\s.-]?\d{4}(?!\w)"
)
_ROLL_RE = re.compile(
    r"\b(?:roll(?:\s*(?:no|number|#))?[:\s-]*)?20\d{2}[A-Z]{2,4}\d{2,6}\b",
    re.IGNORECASE,
)
_ID_DIGITS_RE = re.compile(
    r"\b(?:id|roll|card|student\s*id|phone|contact|tel|mob)\s*(?:no|number|#|:)?\s*[:#-]?\s*[A-Z0-9-]{6,16}\b",
    re.IGNORECASE,
)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_CTRL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def sanitize_text(value: str, max_length: int = 2000) -> str:
    """Strip control characters, HTML tags, and excessive whitespace."""
    cleaned = _CTRL_CHARS_RE.sub("", value or "")
    cleaned = _HTML_TAG_RE.sub("", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:max_length]


def redact_pii(text: str) -> str:
    """Enforce deterministic PII redaction for emails, phones, roll numbers, and IDs."""
    out = _EMAIL_RE.sub("[REDACTED]", text)
    out = _ROLL_RE.sub("[REDACTED]", out)
    out = _ID_DIGITS_RE.sub("[REDACTED]", out)
    out = _PHONE_RE.sub("[REDACTED]", out)
    return out


def _matches_magic_bytes(raw: bytes, mime: str) -> bool:
    if mime == "image/jpeg":
        return raw.startswith(b"\xff\xd8\xff")
    if mime == "image/png":
        return raw.startswith(b"\x89PNG\r\n\x1a\n")
    if mime == "image/webp":
        return len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP"
    return False


def validate_image_upload(
    raw_bytes: bytes,
    declared_mime: str,
) -> tuple[str, bytes]:
    """Validate image size (<= 5MB), MIME allowlist, and magic bytes."""
    mime = (declared_mime or "").lower().strip()
    if mime == "image/jpg":
        mime = "image/jpeg"

    if mime not in ALLOWED_IMAGE_MIMES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Unsupported image MIME type '{declared_mime}'. Allowed: image/jpeg, image/png, image/webp.",
        )

    if len(raw_bytes) == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded image file is empty.",
        )

    if len(raw_bytes) > MAX_IMAGE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Image exceeds maximum allowed size of 5MB ({len(raw_bytes)} bytes received).",
        )

    if not _matches_magic_bytes(raw_bytes, mime):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Image binary signature does not match declared MIME type.",
        )

    # Verify the image actually parses cleanly with Pillow and guard against pixel bombs
    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            if img.width * img.height > 25_000_000:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Image resolution exceeds maximum allowed 25 megapixels.",
                )
            img.verify()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Corrupted or invalid image payload: {exc}",
        ) from exc

    return mime, raw_bytes


def parse_and_validate_image_data_url(data_url: str) -> tuple[str, bytes, str]:
    """Validate a base64 image data URL and return (mime, raw_bytes, normalized_data_url)."""
    match = re.match(r"^data:([^;]+);base64,(.+)$", data_url.strip(), flags=re.DOTALL)
    if not match:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Invalid image data URL format. Expected base64 data URI.",
        )

    declared_mime = match.group(1).strip().lower()
    b64_payload = match.group(2).strip()

    # Fast pre-check before base64 decoding huge payloads
    max_b64_len = ((MAX_IMAGE_BYTES + 2) // 3) * 4 + 64
    if len(b64_payload) > max_b64_len:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Image exceeds maximum allowed size of 5MB.",
        )

    try:
        raw_bytes = base64.b64decode(b64_payload, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Malformed base64 image payload.",
        ) from exc

    mime, validated_bytes = validate_image_upload(raw_bytes, declared_mime)
    normalized_b64 = base64.b64encode(validated_bytes).decode("ascii")
    return mime, validated_bytes, f"data:{mime};base64,{normalized_b64}"


def create_blurred_data_url(raw_bytes: bytes, radius: int = 22) -> str:
    """Create a server-side Gaussian-blurred JPEG data URL for unverified found items."""
    with Image.open(io.BytesIO(raw_bytes)) as img:
        rgb = img.convert("RGB")
        blurred = rgb.filter(ImageFilter.GaussianBlur(radius=radius))
        buf = io.BytesIO()
        blurred.save(buf, format="JPEG", quality=75)
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        return f"data:image/jpeg;base64,{b64}"


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter for sensitive endpoints."""

    def __init__(self, max_requests: int = 10, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._buckets: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def check_and_record(self, key: str) -> None:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            dq = self._buckets[key]
            while dq and dq[0] < cutoff:
                dq.popleft()
            if len(dq) >= self.max_requests:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Rate limit exceeded for verification requests. Please wait before retrying.",
                )
            dq.append(now)

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()
