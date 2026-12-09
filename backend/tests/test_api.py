from __future__ import annotations

import base64
import io
import json
import os
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any

import mongomock
import pytest
from fastapi.testclient import TestClient
from PIL import Image

os.environ["GEMINI_API_KEY"] = "test-offline-mock-key"

from backend import main as backend_main  # noqa: E402
from backend.database import get_db, init_db  # noqa: E402
from backend.main import (  # noqa: E402
    app,
    auth_rate_limiter,
    get_gemini_client,
    recovery_rate_limiter,
    verify_rate_limiter,
)


def _make_png_bytes(color: str = "#1e293b", size: tuple[int, int] = (80, 80)) -> bytes:
    img = Image.new("RGB", size, color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_png_data_url(color: str = "#1e293b") -> str:
    raw = _make_png_bytes(color=color)
    return "data:image/png;base64," + base64.b64encode(raw).decode("ascii")


def _register_and_auth_headers(
    client: TestClient,
    *,
    full_name: str = "Ananya Kulkarni",
    email: str = "ananya@campus.edu",
    roll_number: str = "2024CS1048",
    student_class: str = "CSE-A",
    year: str = "2nd Year",
    password: str = "SecurePass123!",
) -> dict[str, str]:
    resp = client.post(
        "/api/auth/register",
        json={
            "full_name": full_name,
            "email": email,
            "roll_number": roll_number,
            "student_class": student_class,
            "year": year,
            "password": password,
        },
    )
    assert resp.status_code == 201, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


class MockGeminiModels:
    """Deterministic offline mock for google.genai.Client.models."""

    def __init__(self) -> None:
        self.embed_calls: list[str] = []
        self.generate_calls: list[dict[str, Any]] = []
        self.last_matcher_candidate_count: int = 0

    def embed_content(self, model: str, contents: str) -> Any:
        self.embed_calls.append(contents)
        lower = contents.lower()
        if "backpack" in lower or "targus" in lower or "bag" in lower:
            vec = [0.95, 0.15, 0.05, 0.80]
        elif "calculator" in lower or "casio" in lower:
            vec = [0.10, 0.96, 0.12, 0.05]
        elif "umbrella" in lower:
            vec = [0.20, 0.15, 0.95, 0.10]
        else:
            vec = [0.50, 0.50, 0.50, 0.50]
        return SimpleNamespace(embeddings=[SimpleNamespace(values=vec)])

    def generate_content(self, model: str, contents: Any, config: Any = None) -> Any:
        text_parts: list[str] = []
        for content in contents:
            for part in getattr(content, "parts", []) or []:
                if getattr(part, "text", None):
                    text_parts.append(part.text)
        prompt = "\n".join(text_parts)
        self.generate_calls.append({"model": model, "prompt": prompt})

        if "Agent 1 (Intake & Vision Agent)" in prompt:
            if "wallet" in prompt.lower():
                payload = {
                    "item_category": "Wallet",
                    "primary_colors": ["Brown"],
                    "brand_or_model": "Fossil",
                    "distinctive_marks": ["Worn leather corner"],
                    "hidden_verification_clues": [
                        "Library card inside inner zip pocket",
                        "Small coffee receipt from Monday",
                        "Scratch near brass snap button",
                    ],
                    "redacted_public_summary": "Brown Fossil leather wallet with minor corner wear (Roll No: [REDACTED], Contact: [REDACTED]).",
                    "agent_reasoning": "Redacted student roll number, phone, and email; sealed 3 clues.",
                }
            else:
                payload = {
                    "item_category": "Laptop Bag / Backpack",
                    "primary_colors": ["Black", "Navy"],
                    "brand_or_model": "Targus",
                    "distinctive_marks": ["Astronaut zipper charm"],
                    "hidden_verification_clues": [
                        "Blue astronaut charm on front zipper",
                        "Green highlighter inside front pocket",
                        "Two spare AA batteries in side mesh",
                    ],
                    "redacted_public_summary": "Black Targus laptop backpack with zipper charm (Contact: [REDACTED]).",
                    "agent_reasoning": "Extracted visual attributes, redacted PII, and sealed 3 verification clues.",
                }
            return SimpleNamespace(text=json.dumps(payload))

        if "Agent 2 (Matcher Agent)" in prompt:
            marker = "CANDIDATES: "
            candidates_raw = prompt.split(marker, 1)[1].strip()
            candidates = json.loads(candidates_raw)
            self.last_matcher_candidate_count = len(candidates)
            matches = [
                {
                    "candidate_item_id": cand["candidate_item_id"],
                    "confidence_score": 88,
                    "matching_attributes": [
                        cand["extraction"]["item_category"],
                        cand["extraction"]["brand_or_model"],
                        cand["zone_proximity"],
                    ],
                    "reasoning": f"High vector & attribute match in {cand['zone_proximity']}.",
                }
                for cand in candidates
            ]
            return SimpleNamespace(
                text=json.dumps(
                    {
                        "summary_reasoning": f"Evaluated {len(candidates)} pre-filtered candidates.",
                        "matches": matches,
                    }
                )
            )

        if "Agent 3 (Blind Ownership Verification Agent)" in prompt:
            if "(Start interview:" in prompt:
                return SimpleNamespace(
                    text=json.dumps(
                        {
                            "outcome": "ASKING",
                            "agent_message": "Hello! To verify ownership, please describe any keychain or items kept inside the front pouch.",
                            "clues_matched_count": 0,
                            "internal_reasoning": "Opened blind verification with 2 non-leading questions.",
                        }
                    )
                )

            transcript_section = prompt.split("Transcript", 1)[-1]
            user_lines = [
                line[5:].strip().lower()
                for line in transcript_section.splitlines()
                if line.startswith("USER:")
            ]
            combined_user_answers = " ".join(user_lines)
            if "astronaut" in combined_user_answers and (
                "highlighter" in combined_user_answers or "batteries" in combined_user_answers
            ):
                return SimpleNamespace(
                    text=json.dumps(
                        {
                            "outcome": "VERIFIED",
                            "agent_message": "Thank you! You accurately identified the hidden details. Ownership verified.",
                            "clues_matched_count": 2,
                            "internal_reasoning": "Claimant matched 2 of 3 sealed clues.",
                        }
                    )
                )
            return SimpleNamespace(
                text=json.dumps(
                    {
                        "outcome": "REJECTED",
                        "agent_message": "That does not match the sealed details on file.",
                        "clues_matched_count": 0,
                        "internal_reasoning": "Claimant failed to match any sealed clues.",
                    }
                )
            )

        raise AssertionError(f"Unexpected prompt in MockGeminiModels: {prompt[:120]}")


class MockGeminiClient:
    def __init__(self) -> None:
        self.models = MockGeminiModels()


@pytest.fixture()
def test_env(monkeypatch: pytest.MonkeyPatch):
    mongo_client = mongomock.MongoClient()
    test_db = mongo_client["findback_test"]
    init_db(test_db)

    mock_client = MockGeminiClient()

    monkeypatch.setattr(backend_main, "get_database", lambda: test_db)
    monkeypatch.setattr(backend_main, "close_db", lambda: None)

    app.dependency_overrides[get_db] = lambda: test_db
    app.dependency_overrides[get_gemini_client] = lambda: mock_client
    verify_rate_limiter.reset()
    recovery_rate_limiter.reset()
    auth_rate_limiter.reset()

    try:
        with TestClient(app) as client:
            test_db.users.delete_many({})
            test_db.verification_sessions.delete_many({})
            test_db.matches.delete_many({})
            test_db.items.delete_many({})
            test_db.agent_logs.delete_many({})
            yield client, mock_client, test_db
    finally:
        app.dependency_overrides.clear()
        mongo_client.close()


def test_tc01_create_lost_and_found_redacts_pii_and_persists(test_env):
    """TC-01: Creating Lost and Found items redacts PII, links reporter, and persists to MongoDB."""
    client, mock_client, test_db = test_env
    headers = _register_and_auth_headers(client)

    found_resp = client.post(
        "/api/items",
        headers=headers,
        json={
            "type": "found",
            "title": "Brown Leather Wallet (Roll 2024CS1048)",
            "description": "Found near Cafeteria. Roll 2024CS1048, phone 9876543210, email alice@campus.edu. Library card inside.",
            "zone": "Cafeteria",
            "timestamp": "2026-12-09T11:30:00Z",
            "image_data_url": _make_png_data_url("#78350f"),
        },
    )
    assert found_resp.status_code == 201
    found_item = found_resp.json()["item"]

    assert found_item["type"] == "found"
    assert found_item["is_blurred"] is True
    assert "9876543210" not in found_item["extraction"]["redacted_public_summary"]
    assert "2024CS1048" not in found_item["extraction"]["redacted_public_summary"]
    assert "alice@campus.edu" not in found_item["extraction"]["redacted_public_summary"]
    assert "[REDACTED]" in found_item["extraction"]["redacted_public_summary"]
    assert "2024CS1048" not in found_item["title"]

    lost_resp = client.post(
        "/api/items",
        headers=headers,
        json={
            "type": "lost",
            "title": "Lost Brown Leather Wallet",
            "description": "Lost my Fossil wallet near Cafeteria with library card inside. Call 9123456789.",
            "zone": "Cafeteria",
            "timestamp": "2026-12-09T10:00:00Z",
        },
    )
    assert lost_resp.status_code == 201
    lost_item = lost_resp.json()["item"]
    assert lost_item["type"] == "lost"

    assert len(mock_client.models.embed_calls) == 2
    persisted_found = test_db.items.find_one({"id": found_item["id"]})
    persisted_lost = test_db.items.find_one({"id": lost_item["id"]})
    assert persisted_found is not None
    assert persisted_lost is not None
    assert persisted_found["reporter_roll_number"] == "2024CS1048"
    assert persisted_found["reporter_name"] == "Ananya Kulkarni"
    assert isinstance(persisted_found.get("embedding"), list)
    assert len(persisted_found["hidden_verification_clues"]) == 3


def test_tc02_public_items_never_leak_clues_or_recovery_pin(test_env):
    """TC-02: GET /api/items never leaks hidden_verification_clues, reporter PII, or recovery_pin."""
    client, _, _ = test_env
    headers = _register_and_auth_headers(client)

    create_resp = client.post(
        "/api/items",
        headers=headers,
        json={
            "type": "found",
            "title": "Black Targus Backpack",
            "description": "Black backpack with blue astronaut charm, green highlighter, and AA batteries.",
            "zone": "Main Library",
            "timestamp": "2026-12-09T10:00:00Z",
            "image_data_url": _make_png_data_url("#0f172a"),
        },
    )
    assert create_resp.status_code == 201
    item_id = create_resp.json()["item"]["id"]

    verify_resp = client.post(
        f"/api/verify/{item_id}/submit",
        headers=headers,
        json={"answer": "It has a blue astronaut charm and a green highlighter inside."},
    )
    assert verify_resp.status_code == 200
    pin = verify_resp.json()["recovery_pin"]
    assert pin is not None and len(pin) == 6

    list_resp = client.get("/api/items", headers=headers)
    assert list_resp.status_code == 200
    raw_json_text = list_resp.text

    assert "hidden_verification_clues" not in raw_json_text
    assert "recovery_pin" not in raw_json_text
    assert "raw_description" not in raw_json_text
    assert "embedding" not in raw_json_text
    assert "reporter_roll_number" not in raw_json_text
    assert "Ananya Kulkarni" not in raw_json_text
    assert pin not in raw_json_text
    assert "AA batteries" not in raw_json_text

    single_resp = client.get(f"/api/items/{item_id}", headers=headers)
    assert single_resp.status_code == 200
    single_data = single_resp.json()
    assert "hidden_verification_clues" not in single_data
    assert "recovery_pin" not in single_data
    assert single_data["status"] == "verified"
    assert single_data["is_blurred"] is False

    # Verify /api/matches, /api/logs, and /api/bootstrap never expose secrets or PINs
    for endpoint in ("/api/matches", "/api/logs", "/api/bootstrap"):
        ep_resp = client.get(endpoint, headers=headers)
        assert ep_resp.status_code == 200
        ep_text = ep_resp.text
        assert "hidden_verification_clues" not in ep_text
        assert "recovery_pin" not in ep_text
        assert "password_hash" not in ep_text
        assert pin not in ep_text


def test_tc03_matcher_rejects_causal_violation_and_ranks_valid_matches(test_env):
    """TC-03: Agent 2 rejects found_timestamp < lost_timestamp and ranks valid nearby matches >= 70%."""
    client, mock_client, _ = test_env
    headers = _register_and_auth_headers(client)

    early_found = client.post(
        "/api/items",
        headers=headers,
        json={
            "type": "found",
            "title": "Black Targus Laptop Backpack (Early)",
            "description": "Black Targus backpack found early morning.",
            "zone": "Main Library",
            "timestamp": "2026-12-09T09:00:00Z",
        },
    )
    assert early_found.status_code == 201
    early_found_id = early_found.json()["item"]["id"]

    lost_resp = client.post(
        "/api/items",
        headers=headers,
        json={
            "type": "lost",
            "title": "Black Targus Laptop Backpack",
            "description": "Lost my black Targus backpack near Main Library.",
            "zone": "Main Library",
            "timestamp": "2026-12-09T12:00:00Z",
        },
    )
    assert lost_resp.status_code == 201
    lost_id = lost_resp.json()["item"]["id"]

    match_res_1 = client.post(f"/api/items/{lost_id}/match", headers=headers).json()
    assert match_res_1["matches"] == []
    assert len(match_res_1["rejected"]) == 1
    assert match_res_1["rejected"][0]["found_item_id"] == early_found_id
    assert match_res_1["rejected"][0]["causal_time_valid"] is False

    valid_found = client.post(
        "/api/items",
        headers=headers,
        json={
            "type": "found",
            "title": "Black Targus Backpack (Valid Time)",
            "description": "Found black Targus laptop backpack in Lecture Block A.",
            "zone": "Lecture Block A",
            "timestamp": "2026-12-09T13:30:00Z",
        },
    )
    assert valid_found.status_code == 201
    valid_found_id = valid_found.json()["item"]["id"]

    match_res_2 = client.post(f"/api/items/{lost_id}/match", headers=headers).json()
    assert len(match_res_2["matches"]) == 1
    top_match = match_res_2["matches"][0]
    assert top_match["found_item_id"] == valid_found_id
    assert top_match["causal_time_valid"] is True
    assert top_match["confidence_score"] >= 70

    for idx in range(4):
        client.post(
            "/api/items",
            headers=headers,
            json={
                "type": "found",
                "title": f"Extra Backpack Candidate {idx}",
                "description": "Black Targus laptop backpack extra candidate.",
                "zone": "Cafeteria",
                "timestamp": f"2026-12-09T14:0{idx}:00Z",
            },
        )
    client.post(f"/api/items/{lost_id}/match", headers=headers)
    assert mock_client.models.last_matcher_candidate_count == 3


def test_tc04_verification_succeeds_and_locks_out_after_two_failed_attempts(test_env):
    """TC-04: Agent 3 returns 6-digit recovery_pin on valid clues and locks out after 2 failed attempts."""
    client, _, _ = test_env
    attacker_headers = _register_and_auth_headers(
        client,
        full_name="Attacker Student",
        email="attacker@campus.edu",
        roll_number="2024CS9999",
    )
    owner_headers = _register_and_auth_headers(
        client,
        full_name="True Owner",
        email="owner@campus.edu",
        roll_number="2024CS1001",
    )

    found_resp = client.post(
        "/api/items",
        headers=owner_headers,
        json={
            "type": "found",
            "title": "Black Targus Backpack",
            "description": "Black backpack with blue astronaut keychain and green highlighter.",
            "zone": "Main Library",
            "timestamp": "2026-12-09T10:00:00Z",
            "image_data_url": _make_png_data_url("#1e293b"),
        },
    )
    assert found_resp.status_code == 201
    item_id = found_resp.json()["item"]["id"]

    start_attacker = client.post(f"/api/verify/{item_id}/start", headers=attacker_headers)
    assert start_attacker.status_code == 200

    fail_1 = client.post(
        f"/api/verify/{item_id}/submit",
        headers=attacker_headers,
        json={"answer": "Red Nike backpack with stickers"},
    )
    assert fail_1.status_code == 200
    assert fail_1.json()["failed_attempts"] == 1
    assert fail_1.json()["is_locked"] is False

    fail_2 = client.post(
        f"/api/verify/{item_id}/submit",
        headers=attacker_headers,
        json={"answer": "Silver MacBook inside"},
    )
    assert fail_2.status_code == 200
    assert fail_2.json()["failed_attempts"] == 2
    assert fail_2.json()["is_locked"] is True
    assert fail_2.json()["outcome"] == "LOCKED"

    blocked_3 = client.post(
        f"/api/verify/{item_id}/submit",
        headers=attacker_headers,
        json={"answer": "Blue astronaut charm and green highlighter"},
    )
    assert blocked_3.status_code in (403, 429)

    start_owner = client.post(f"/api/verify/{item_id}/start", headers=owner_headers)
    assert start_owner.status_code == 200

    success = client.post(
        f"/api/verify/{item_id}/submit",
        headers=owner_headers,
        json={"answer": "Blue astronaut charm on front zipper and a green highlighter inside."},
    )
    assert success.status_code == 200
    body = success.json()
    assert body["outcome"] == "VERIFIED"
    assert body["recovery_pin"] is not None
    assert len(body["recovery_pin"]) == 6
    assert body["recovery_pin"].isdigit()
    assert body["recovery_qr_data_url"].startswith("data:image/png;base64,")
    assert body["unblurred_image_data_url"] is not None
    channels = {n["channel"] for n in body["notifications"]}
    assert channels == {"Email", "WhatsApp"}


def test_tc05_oversized_or_invalid_file_uploads_rejected(test_env):
    """TC-05: Oversized (>5MB) or invalid file uploads return HTTP 400/422 cleanly."""
    client, _, _ = test_env
    headers = _register_and_auth_headers(client)

    bad_mime_json = client.post(
        "/api/items",
        headers=headers,
        json={
            "type": "found",
            "title": "Test Item",
            "description": "Found near Main Library desk.",
            "zone": "Main Library",
            "timestamp": "2026-12-09T10:00:00Z",
            "image_data_url": "data:application/pdf;base64," + base64.b64encode(b"%PDF-1.4").decode(),
        },
    )
    assert bad_mime_json.status_code in (400, 422)

    spoofed = client.post(
        "/api/items/upload",
        headers=headers,
        data={
            "type": "found",
            "title": "Spoofed Image",
            "description": "Found near Main Library desk.",
            "zone": "Main Library",
            "timestamp": "2026-12-09T10:00:00Z",
        },
        files={"image": ("evil.png", b"#!/bin/sh\necho pwned\n", "image/png")},
    )
    assert spoofed.status_code in (400, 422)

    oversized_bytes = b"\x89PNG\r\n\x1a\n" + b"0" * (5 * 1024 * 1024 + 1024)
    oversized_multipart = client.post(
        "/api/items/upload",
        headers=headers,
        data={
            "type": "found",
            "title": "Huge Image",
            "description": "Found near Main Library desk.",
            "zone": "Main Library",
            "timestamp": "2026-12-09T10:00:00Z",
        },
        files={"image": ("huge.png", oversized_bytes, "image/png")},
    )
    assert oversized_multipart.status_code in (400, 422)

    oversized_b64 = base64.b64encode(oversized_bytes).decode("ascii")
    oversized_json = client.post(
        "/api/items",
        headers=headers,
        json={
            "type": "found",
            "title": "Huge Base64 Image",
            "description": "Found near Main Library desk.",
            "zone": "Main Library",
            "timestamp": "2026-12-09T10:00:00Z",
            "image_data_url": f"data:image/png;base64,{oversized_b64}",
        },
    )
    assert oversized_json.status_code in (400, 422)

    # Disallowed MIME types (.exe, .svg, .html) must be rejected cleanly
    disallowed_samples = [
        ("payload.exe", b"MZ\x90\x00", "application/x-msdownload"),
        ("xss.svg", b"<svg onload=alert(1)></svg>", "image/svg+xml"),
        ("phish.html", b"<html><script>alert(1)</script></html>", "text/html"),
        ("fake.exe", b"MZ\x90\x00", "image/jpeg"),
    ]
    for fname, content, mime in disallowed_samples:
        bad_resp = client.post(
            "/api/items/upload",
            headers=headers,
            data={
                "report_type": "FOUND",
                "title": "Disallowed File Test",
                "description": "Found near Main Library desk.",
                "zone": "Main Library",
                "timestamp": "2026-12-09T10:00:00Z",
            },
            files={"image": (fname, content, mime)},
        )
        assert bad_resp.status_code in (400, 422), f"Expected rejection for {fname} ({mime})"


def test_tc06_student_registration_and_duplicate_rejection(test_env):
    """TC-06: Student registration hashes password, returns JWT, and rejects duplicate email/roll number."""
    client, _, test_db = test_env

    reg = client.post(
        "/api/auth/register",
        json={
            "full_name": "Rohan Verma",
            "email": "Rohan.Verma@Campus.Edu",
            "roll_number": "2024aiml022",
            "student_class": "AIML-2C",
            "year": "3rd Year",
            "password": "StrongPassword99",
        },
    )
    assert reg.status_code == 201
    body = reg.json()
    assert body["token_type"] == "bearer"
    assert body["access_token"]
    assert body["student"]["email"] == "rohan.verma@campus.edu"
    assert body["student"]["roll_number"] == "2024AIML022"
    assert "password_hash" not in reg.text

    stored = test_db.users.find_one({"roll_number": "2024AIML022"})
    assert stored is not None
    assert stored["password_hash"] != "StrongPassword99"

    # Duplicate email rejected (HTTP 409)
    dup_email = client.post(
        "/api/auth/register",
        json={
            "full_name": "Another Student",
            "email": "rohan.verma@campus.edu",
            "roll_number": "2024CSE099",
            "student_class": "CSE-B",
            "year": "1st Year",
            "password": "StrongPassword99",
        },
    )
    assert dup_email.status_code == 409

    # Duplicate roll number rejected (HTTP 409)
    dup_roll = client.post(
        "/api/auth/register",
        json={
            "full_name": "Another Student",
            "email": "other@campus.edu",
            "roll_number": "2024AIML022",
            "student_class": "CSE-B",
            "year": "1st Year",
            "password": "StrongPassword99",
        },
    )
    assert dup_roll.status_code == 409


def test_tc07_student_login_and_unauthenticated_protection(test_env):
    """TC-07: Login works via email or roll number; unauthenticated access to protected routes returns 401."""
    client, _, _ = test_env

    # Unauthenticated access must be blocked with HTTP 401
    assert client.get("/api/items").status_code == 401
    assert client.get("/api/bootstrap").status_code == 401
    assert client.get("/api/matches").status_code == 401
    assert (
        client.post(
            "/api/items",
            json={
                "type": "lost",
                "title": "Phone",
                "description": "Lost phone near library.",
                "zone": "Main Library",
                "timestamp": "2026-12-09T10:00:00Z",
            },
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/verify/fake-id/submit",
            json={"answer": "some detail"},
        ).status_code
        == 401
    )

    # Register student
    client.post(
        "/api/auth/register",
        json={
            "full_name": "Meera Nair",
            "email": "meera@campus.edu",
            "roll_number": "2024ECE015",
            "student_class": "ECE-B",
            "year": "4th Year",
            "password": "MeeraPassword!88",
        },
    )

    # Login by email
    login_email = client.post(
        "/api/auth/login",
        json={"identifier": "meera@campus.edu", "password": "MeeraPassword!88"},
    )
    assert login_email.status_code == 200
    assert login_email.json()["student"]["roll_number"] == "2024ECE015"

    # Login by roll number (case-insensitive)
    login_roll = client.post(
        "/api/auth/login",
        json={"identifier": "2024ece015", "password": "MeeraPassword!88"},
    )
    assert login_roll.status_code == 200
    token = login_roll.json()["access_token"]

    # Wrong password returns 401
    bad_login = client.post(
        "/api/auth/login",
        json={"identifier": "2024ECE015", "password": "WrongPassword"},
    )
    assert bad_login.status_code == 401

    # Authenticated access succeeds
    me_resp = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me_resp.status_code == 200
    assert me_resp.json()["full_name"] == "Meera Nair"
    assert client.get("/api/items", headers={"Authorization": f"Bearer {token}"}).status_code == 200


def test_tc08_found_item_submission_survives_gemini_and_embedding_errors(test_env):
    """TC-08: Submitting a Found item with photo succeeds (201) even if Gemini/embedding fails."""
    client, _, test_db = test_env
    headers = _register_and_auth_headers(client)

    class FailingGeminiModels:
        def embed_content(self, model: str, contents: str) -> Any:
            raise RuntimeError(f"404 NOT_FOUND: models/{model} is not found")

        def generate_content(self, model: str, contents: Any, config: Any = None) -> Any:
            raise RuntimeError("429 RESOURCE_EXHAUSTED: rate limited")

    class FailingGeminiClient:
        models = FailingGeminiModels()

    app.dependency_overrides[get_gemini_client] = lambda: FailingGeminiClient()

    found_resp = client.post(
        "/api/items",
        headers=headers,
        json={
            "type": "found",
            "title": "Blue HydroFlask Water Bottle",
            "description": "Found outside Sports Complex. Phone 9876543210, dent on bottom rim, mountain sticker.",
            "zone": "Sports Complex",
            "timestamp": "2026-12-09T12:15:00Z",
            "image_data_url": _make_png_data_url("#2563eb"),
        },
    )
    assert found_resp.status_code == 201, found_resp.text
    body = found_resp.json()
    assert body["item"]["type"] == "found"
    assert body["item"]["is_blurred"] is True
    assert "9876543210" not in body["item"]["extraction"]["redacted_public_summary"]
    assert "[REDACTED]" in body["item"]["extraction"]["redacted_public_summary"]
    assert "_id" not in found_resp.text

    stored = test_db.items.find_one({"id": body["item"]["id"]})
    assert stored is not None
    assert isinstance(stored.get("embedding"), list)
    assert len(stored["embedding"]) == 64


def test_tc09_forgot_registered_email_lookup(test_env):
    """TC-09: Forgot-email returns masked email on matching roll_number + full_name and rejects mismatches."""
    client, _, _ = test_env
    _register_and_auth_headers(
        client,
        full_name="Shanmukh Rao",
        email="shanmukh@college.edu",
        roll_number="2024CSE042",
        student_class="CSE-A",
        year="3rd Year",
    )

    found = client.post(
        "/api/auth/forgot-email",
        json={"roll_number": "2024cse042", "full_name": "shanmukh rao"},
    )
    assert found.status_code == 200
    data = found.json()
    assert data["roll_number"] == "2024CSE042"
    assert data["masked_email"] == "sh******@college.edu"
    assert "shanmukh@college.edu" not in found.text

    # Mismatched name returns 404
    mismatch = client.post(
        "/api/auth/forgot-email",
        json={"roll_number": "2024CSE042", "full_name": "Wrong Student"},
    )
    assert mismatch.status_code == 404

    # Unknown roll number returns 404
    unknown = client.post(
        "/api/auth/forgot-email",
        json={"roll_number": "2024XXX999", "full_name": "Shanmukh Rao"},
    )
    assert unknown.status_code == 404


def test_tc10_forgot_password_reset_flow_and_validation(test_env):
    """TC-10: Password reset issues 6-digit OTP, rejects wrong/expired codes, updates password & logs in."""
    client, _, test_db = test_env
    _register_and_auth_headers(
        client,
        full_name="Kavya Sharma",
        email="kavya@college.edu",
        roll_number="2024AIML011",
        password="OldPassword123!",
    )

    # 1. Request reset code
    req_resp = client.post(
        "/api/auth/forgot-password/request",
        json={"identifier": "2024AIML011"},
    )
    assert req_resp.status_code == 200
    req_data = req_resp.json()
    assert req_data["delivery_mode"] == "dev_preview"
    reset_code = req_data["dev_reset_code"]
    assert reset_code is not None and len(reset_code) == 6 and reset_code.isdigit()
    assert req_data["masked_email"] == "ka****@college.edu"

    user_doc = test_db.users.find_one({"roll_number": "2024AIML011"})
    assert user_doc is not None
    assert user_doc.get("reset_code_hash")
    assert user_doc.get("reset_expires_at")

    # 2. Wrong reset code returns 400
    wrong_code = "000000" if reset_code != "000000" else "999999"
    bad_reset = client.post(
        "/api/auth/forgot-password/reset",
        json={
            "identifier": "kavya@college.edu",
            "reset_code": wrong_code,
            "new_password": "NewPassword456!",
        },
    )
    assert bad_reset.status_code == 400

    # 3. Expired reset code is rejected with 400 and cleared
    test_db.users.update_one(
        {"roll_number": "2024AIML011"},
        {"$set": {"reset_expires_at": datetime.now(timezone.utc) - timedelta(minutes=1)}},
    )
    expired_reset = client.post(
        "/api/auth/forgot-password/reset",
        json={
            "identifier": "kavya@college.edu",
            "reset_code": reset_code,
            "new_password": "NewPassword456!",
        },
    )
    assert expired_reset.status_code == 400
    assert "expired" in expired_reset.json()["detail"].lower()

    # 4. Request fresh code and reset password successfully
    fresh_req = client.post(
        "/api/auth/forgot-password/request",
        json={"identifier": "kavya@college.edu"},
    )
    assert fresh_req.status_code == 200
    fresh_code = fresh_req.json()["dev_reset_code"]

    success_reset = client.post(
        "/api/auth/forgot-password/reset",
        json={
            "identifier": "2024AIML011",
            "reset_code": fresh_code,
            "new_password": "NewPassword456!",
        },
    )
    assert success_reset.status_code == 200

    # Verify reset fields were cleared
    updated_user = test_db.users.find_one({"roll_number": "2024AIML011"})
    assert "reset_code_hash" not in updated_user
    assert "reset_expires_at" not in updated_user

    # Old password fails, new password succeeds
    old_login = client.post(
        "/api/auth/login",
        json={"identifier": "kavya@college.edu", "password": "OldPassword123!"},
    )
    assert old_login.status_code == 401

    new_login = client.post(
        "/api/auth/login",
        json={"identifier": "kavya@college.edu", "password": "NewPassword456!"},
    )
    assert new_login.status_code == 200
    assert new_login.json()["student"]["roll_number"] == "2024AIML011"


def test_tc11_report_type_found_and_lost_persistence_and_blur_rule(test_env):
    """TC-11: Found flow persists report_type=='FOUND' with status=='open' & blurred; Lost persists 'LOST' unblurred."""
    client, _, test_db = test_env
    headers = _register_and_auth_headers(client)

    # Submitting without report_type or type must not silently default to LOST
    missing_type = client.post(
        "/api/items",
        headers=headers,
        json={
            "title": "Missing Type Item",
            "description": "Should fail validation when report_type is omitted.",
            "zone": "Main Library",
            "timestamp": "2026-12-09T10:00:00Z",
        },
    )
    assert missing_type.status_code == 422

    # 1. Submit via Found flow with photo
    found_resp = client.post(
        "/api/items",
        headers=headers,
        json={
            "report_type": "FOUND",
            "title": "Silver Keychain Set",
            "description": "Found near Admin Block reception with blue fob.",
            "zone": "Admin Block",
            "timestamp": "2026-12-09T12:00:00Z",
            "image_data_url": _make_png_data_url("#64748b"),
        },
    )
    assert found_resp.status_code == 201, found_resp.text
    found_item = found_resp.json()["item"]
    assert found_item["report_type"] == "FOUND"
    assert found_item["type"] == "found"
    assert found_item["status"] == "open"
    assert found_item["is_blurred"] is True

    stored_found = test_db.items.find_one({"id": found_item["id"]})
    assert stored_found is not None
    assert stored_found["report_type"] == "FOUND"
    assert stored_found["status"] == "open"

    # 2. Submit via Lost flow with reference photo (different category so no match)
    lost_resp = client.post(
        "/api/items",
        headers=headers,
        json={
            "report_type": "LOST",
            "title": "Black Umbrella",
            "description": "Left my black umbrella in Cafeteria corner.",
            "zone": "Cafeteria",
            "timestamp": "2026-12-09T10:30:00Z",
            "image_data_url": _make_png_data_url("#0f172a"),
        },
    )
    assert lost_resp.status_code == 201, lost_resp.text
    lost_item = lost_resp.json()["item"]
    assert lost_item["report_type"] == "LOST"
    assert lost_item["type"] == "lost"
    assert lost_item["is_blurred"] is False

    stored_lost = test_db.items.find_one({"id": lost_item["id"]})
    assert stored_lost is not None
    assert stored_lost["report_type"] == "LOST"


def test_tc12_idor_session_hijack_and_unauthorized_recover_blocked(test_env):
    """TC-12: Session IDOR cannot steal another student's PIN; unauthorized recover returns 403; invalid JWT returns 401."""
    client, _, _ = test_env
    owner_headers = _register_and_auth_headers(
        client,
        full_name="Owner One",
        email="owner1@campus.edu",
        roll_number="2024CS0101",
    )
    other_headers = _register_and_auth_headers(
        client,
        full_name="Other Student",
        email="other2@campus.edu",
        roll_number="2024CS0202",
    )

    # Invalid bearer token must be rejected with 401
    assert (
        client.get("/api/items", headers={"Authorization": "Bearer invalid.jwt.token"}).status_code
        == 401
    )

    # Owner creates a found item & verifies it
    found_resp = client.post(
        "/api/items",
        headers=owner_headers,
        json={
            "report_type": "FOUND",
            "title": "Black Targus Backpack",
            "description": "Black backpack with blue astronaut charm and green highlighter.",
            "zone": "Main Library",
            "timestamp": "2026-12-09T10:00:00Z",
        },
    )
    assert found_resp.status_code == 201
    item_id = found_resp.json()["item"]["id"]

    start_owner = client.post(f"/api/verify/{item_id}/start", headers=owner_headers)
    owner_session_id = start_owner.json()["session_id"]

    verify_owner = client.post(
        f"/api/verify/{item_id}/submit",
        headers=owner_headers,
        json={
            "session_id": owner_session_id,
            "answer": "Blue astronaut charm and green highlighter inside.",
        },
    )
    assert verify_owner.status_code == 200
    assert verify_owner.json()["outcome"] == "VERIFIED"
    owner_pin = verify_owner.json()["recovery_pin"]
    assert owner_pin is not None

    # IDOR attempt: Other student passes owner's session_id -> must NOT get owner's PIN
    idor_attempt = client.post(
        f"/api/verify/{item_id}/submit",
        headers=other_headers,
        json={"session_id": owner_session_id, "answer": "Guessing details"},
    )
    assert idor_attempt.status_code == 200
    assert idor_attempt.json()["recovery_pin"] is None
    assert idor_attempt.json()["session_id"] != owner_session_id

    # Third student (not reporter, not verified claimant) cannot mark recovered -> 403
    third_headers = _register_and_auth_headers(
        client,
        full_name="Third Student",
        email="third3@campus.edu",
        roll_number="2024CS0303",
    )
    forbidden_recover = client.post(f"/api/items/{item_id}/recover", headers=third_headers)
    assert forbidden_recover.status_code == 403

    # Verified owner/reporter can confirm physical handoff -> status transitions to recovered
    ok_recover = client.post(f"/api/items/{item_id}/recover", headers=owner_headers)
    assert ok_recover.status_code == 200
    assert ok_recover.json()["status"] == "recovered"
