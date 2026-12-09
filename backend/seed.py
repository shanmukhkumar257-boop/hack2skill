from __future__ import annotations

import base64
import io
from datetime import datetime, timedelta, timezone

from PIL import Image, ImageDraw
from pymongo.database import Database

from .agents import cosine_similarity, get_zone_proximity


def _iso_hours_ago(hours: float) -> str:
    dt = datetime.now(timezone.utc) - timedelta(hours=hours)
    return dt.replace(microsecond=0).isoformat()


def _deterministic_embedding(seed_vec: list[float]) -> list[float]:
    """Produce a small normalized unit vector for sample items without API calls."""
    norm = sum(x * x for x in seed_vec) ** 0.5 or 1.0
    return [round(x / norm, 6) for x in seed_vec]


def _render_sample_png_bytes(kind: str) -> bytes:
    """Render clean sample item illustrations server-side using Pillow."""
    img = Image.new("RGB", (640, 440), "#e2e8f0")
    draw = ImageDraw.Draw(img)
    draw.ellipse((130, 327, 510, 383), fill="#cbd5e1")

    if kind == "bag":
        draw.rounded_rectangle((195, 85, 445, 350), radius=36, fill="#1e293b")
        draw.rounded_rectangle((220, 195, 420, 320), radius=20, fill="#0f172a")
        draw.line((230, 205, 410, 205), fill="#64748b", width=4)
        draw.rounded_rectangle((380, 230, 404, 262), radius=8, fill="#38bdf8")
        draw.ellipse((385, 235, 399, 249), fill="#0284c7")
    elif kind == "calc":
        draw.rounded_rectangle((225, 65, 415, 375), radius=18, fill="#1e293b")
        draw.rectangle((236, 76, 404, 364), outline="#94a3b8", width=3)
        draw.rounded_rectangle((248, 92, 392, 150), radius=6, fill="#cbd5e1")
        for r in range(5):
            for col in range(4):
                fill = "#2563eb" if (r == 4 and col == 3) else "#334155"
                x0, y0 = 250 + col * 36, 175 + r * 36
                draw.rounded_rectangle((x0, y0, x0 + 28, y0 + 24), radius=5, fill=fill)
    else:
        draw.line((260, 20, 320, 145), fill="#1d4ed8", width=16)
        draw.line((320, 145, 380, 20), fill="#1d4ed8", width=16)
        draw.ellipse((276, 67, 294, 85), fill="#f59e0b")
        draw.rounded_rectangle(
            (230, 150, 410, 375), radius=14, fill="#ffffff", outline="#2563eb", width=6
        )
        draw.rectangle((236, 156, 404, 194), fill="#1e40af")
        draw.rectangle((250, 210, 306, 278), fill="#cbd5e1")
        draw.rectangle((318, 220, 390, 232), fill="#0f172a")
        draw.rectangle((318, 244, 378, 256), fill="#0f172a")

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _to_png_data_url(raw: bytes) -> str:
    return "data:image/png;base64," + base64.b64encode(raw).decode("ascii")


def seed_sample_data(db: Database) -> None:
    """Populate initial campus Lost & Found sample data if the MongoDB items collection is empty."""
    if db.items.count_documents({}) > 0:
        return

    from .security import create_blurred_data_url

    bag_bytes = _render_sample_png_bytes("bag")
    calc_bytes = _render_sample_png_bytes("calc")
    id_bytes = _render_sample_png_bytes("id")

    bag_vec = _deterministic_embedding([0.92, 0.12, 0.05, 0.85, 0.10, 0.30, 0.72, 0.15])
    bag_found_vec = _deterministic_embedding([0.90, 0.14, 0.06, 0.84, 0.12, 0.32, 0.70, 0.16])
    calc_vec = _deterministic_embedding([0.10, 0.95, 0.15, 0.05, 0.88, 0.20, 0.10, 0.80])
    calc_found_vec = _deterministic_embedding([0.11, 0.94, 0.14, 0.06, 0.87, 0.22, 0.09, 0.81])
    id_vec = _deterministic_embedding([0.08, 0.12, 0.96, 0.20, 0.10, 0.91, 0.15, 0.25])

    now_dt = datetime.now(timezone.utc)
    samples = [
        {
            "id": "sample-lost-bag",
            "type": "lost",
            "report_type": "LOST",
            "title": "Black Laptop Backpack with Space Keychain",
            "raw_description": "Left my black Targus laptop backpack near the 2nd floor silent study cubicles.",
            "zone": "Main Library",
            "timestamp": _iso_hours_ago(5),
            "image_data_url": None,
            "blurred_image_data_url": None,
            "status": "matched",
            "is_sample": True,
            "item_category": "Laptop Bag / Backpack",
            "primary_colors": ["Black", "Dark Slate"],
            "brand_or_model": "Targus",
            "distinctive_marks": ["Astronaut keychain on front zipper", "Frayed front seam"],
            "redacted_public_summary": "Black Targus laptop backpack with an astronaut charm on the front zipper, last seen in Main Library.",
            "hidden_verification_clues": [
                "Blue enamel astronaut keychain on front pocket",
                "Green highlighter in front pouch",
                "Lost near 2nd floor silent cubicles",
            ],
            "embedding": bag_vec,
            "recovery_pin": None,
            "recovery_qr_data_url": None,
            "pickup_location": None,
            "created_at": now_dt - timedelta(seconds=5),
        },
        {
            "id": "sample-found-bag",
            "type": "found",
            "report_type": "FOUND",
            "title": "Black Laptop Backpack (Found near Hall 102)",
            "raw_description": "Black laptop bag outside Lecture Block A with blue astronaut keychain, green highlighter + AA batteries inside, and coffee stain on bottom-right seam.",
            "zone": "Lecture Block A",
            "timestamp": _iso_hours_ago(3),
            "image_data_url": _to_png_data_url(bag_bytes),
            "blurred_image_data_url": create_blurred_data_url(bag_bytes),
            "status": "matched",
            "is_sample": True,
            "item_category": "Laptop Bag / Backpack",
            "primary_colors": ["Black", "Blue accent"],
            "brand_or_model": "Targus (15-inch)",
            "distinctive_marks": ["Zipper charm attached", "Minor seam wear"],
            "redacted_public_summary": "Black 15-inch laptop backpack found outside Lecture Block A with a charm on the front zipper.",
            "hidden_verification_clues": [
                "Blue enamel astronaut keychain on front pocket zipper",
                "Front pouch has a green highlighter and two spare AA batteries",
                "Small dried coffee stain near the bottom-right stitched seam",
            ],
            "embedding": bag_found_vec,
            "recovery_pin": None,
            "recovery_qr_data_url": None,
            "pickup_location": None,
            "created_at": now_dt - timedelta(seconds=4),
        },
        {
            "id": "sample-lost-calc",
            "type": "lost",
            "report_type": "LOST",
            "title": "Casio Scientific Calculator (fx-991EX)",
            "raw_description": "Dropped my Casio fx-991EX ClassWiz after Applied Math tutorial in Lecture Block A.",
            "zone": "Lecture Block A",
            "timestamp": _iso_hours_ago(4),
            "image_data_url": None,
            "blurred_image_data_url": None,
            "status": "matched",
            "is_sample": True,
            "item_category": "Scientific Calculator",
            "primary_colors": ["Dark Slate"],
            "brand_or_model": "Casio fx-991EX",
            "distinctive_marks": ["Light diagonal scratch on case"],
            "redacted_public_summary": "Casio fx-991EX ClassWiz scientific calculator lost after lecture in Lecture Block A.",
            "hidden_verification_clues": [
                "Initials A.K. scratched on back sliding cover",
                "Yellow smiley sticker inside battery flap",
                "Missing top-right rubber foot pad",
            ],
            "embedding": calc_vec,
            "recovery_pin": None,
            "recovery_qr_data_url": None,
            "pickup_location": None,
            "created_at": now_dt - timedelta(seconds=3),
        },
        {
            "id": "sample-found-calc",
            "type": "found",
            "report_type": "FOUND",
            "title": "Casio Scientific Calculator",
            "raw_description": "Found in row 4 of Lecture Hall A2. Scratched initials A.K., yellow smiley sticker in battery flap, missing top-right rubber foot.",
            "zone": "Lecture Block A",
            "timestamp": _iso_hours_ago(2),
            "image_data_url": _to_png_data_url(calc_bytes),
            "blurred_image_data_url": create_blurred_data_url(calc_bytes),
            "status": "matched",
            "is_sample": True,
            "item_category": "Scientific Calculator",
            "primary_colors": ["Dark Grey", "Black"],
            "brand_or_model": "Casio fx-991EX",
            "distinctive_marks": ["Faint side scratch on casing"],
            "redacted_public_summary": "Dark grey Casio fx-991EX scientific calculator found inside Lecture Block A.",
            "hidden_verification_clues": [
                "Initials A.K. scratched lightly on back sliding cover",
                "Tiny yellow smiley sticker tucked inside battery cover flap",
                "Missing the top-right rubber grip foot on the back",
            ],
            "embedding": calc_found_vec,
            "recovery_pin": None,
            "recovery_qr_data_url": None,
            "pickup_location": None,
            "created_at": now_dt - timedelta(seconds=2),
        },
        {
            "id": "sample-found-id",
            "type": "found",
            "report_type": "FOUND",
            "title": "Blue-Trimmed Student ID Holder & Lanyard",
            "raw_description": "Found near Cafeteria counter. Roll [REDACTED], phone [REDACTED]. Gold IEEE pin on lanyard, Tuesday library receipt in back, cracked bottom-left corner.",
            "zone": "Cafeteria",
            "timestamp": _iso_hours_ago(1),
            "image_data_url": _to_png_data_url(id_bytes),
            "blurred_image_data_url": create_blurred_data_url(id_bytes),
            "status": "open",
            "is_sample": True,
            "item_category": "ID Card & Lanyard",
            "primary_colors": ["Blue", "White", "Clear"],
            "brand_or_model": "Campus Student ID Holder",
            "distinctive_marks": ["Blue lanyard", "Plastic sleeve wear"],
            "redacted_public_summary": "Blue-trimmed campus student ID holder on a lanyard (Roll No: [REDACTED], Contact: [REDACTED]) found in Cafeteria.",
            "hidden_verification_clues": [
                "Gold metallic IEEE pin pinned onto the blue lanyard strap",
                "Folded library return receipt from Tuesday tucked in the rear sleeve",
                "Cracked bottom-left plastic corner on the clear holder",
            ],
            "embedding": id_vec,
            "recovery_pin": None,
            "recovery_qr_data_url": None,
            "pickup_location": None,
            "created_at": now_dt - timedelta(seconds=1),
        },
    ]
    db.items.insert_many(samples)

    bag_z_score, bag_z_label = get_zone_proximity("Main Library", "Lecture Block A")
    calc_z_score, calc_z_label = get_zone_proximity("Lecture Block A", "Lecture Block A")

    matches = [
        {
            "id": "sample-lost-bag__sample-found-bag",
            "lost_item_id": "sample-lost-bag",
            "found_item_id": "sample-found-bag",
            "confidence_score": 94,
            "vector_similarity": cosine_similarity(bag_vec, bag_found_vec),
            "zone_proximity_score": bag_z_score,
            "zone_proximity_label": bag_z_label,
            "causal_time_valid": True,
            "matching_attributes": [
                "Laptop Bag / Backpack",
                "Targus",
                "Black",
                "Astronaut keychain",
            ],
            "reasoning": "Strong semantic and attribute alignment (Black Targus laptop backpack with astronaut keychain). Found 2 hours after lost report in adjacent Lecture Block A.",
            "created_at": now_dt,
        },
        {
            "id": "sample-lost-calc__sample-found-calc",
            "lost_item_id": "sample-lost-calc",
            "found_item_id": "sample-found-calc",
            "confidence_score": 97,
            "vector_similarity": cosine_similarity(calc_vec, calc_found_vec),
            "zone_proximity_score": calc_z_score,
            "zone_proximity_label": calc_z_label,
            "causal_time_valid": True,
            "matching_attributes": [
                "Casio fx-991EX",
                "Same zone: Lecture Block A",
                "Casing scratch",
            ],
            "reasoning": "Exact model match (Casio fx-991EX) within Lecture Block A, found 2 hours after the lost report.",
            "created_at": now_dt,
        },
    ]
    db.matches.insert_many(matches)

    now_str = now_dt.isoformat()
    logs = [
        {
            "id": 1,
            "agent": "Coordinator",
            "level": "info",
            "action": "Initialized FindBack AI 4-Agent Backend (MongoDB)",
            "reasoning": "Seeded 5 sample Lost & Found items with cached embeddings in MongoDB. Found photos stay blurred server-side until Agent 3 verifies ownership.",
            "metadata_text": None,
            "timestamp": now_str,
        },
        {
            "id": 2,
            "agent": "Agent 1 · Intake & Vision",
            "level": "success",
            "action": "Redacted PII & sealed 3 hidden clues per item",
            "reasoning": "Masked roll numbers & phone digits on Cafeteria Student ID Holder; sealed 3 private verification clues in MongoDB.",
            "metadata_text": None,
            "timestamp": now_str,
        },
        {
            "id": 3,
            "agent": "Agent 2 · Matcher",
            "level": "success",
            "action": "Pre-scored 2 high-confidence sample matches",
            "reasoning": "Matched Laptop Bag (94%) and Casio Calculator (97%) using cached cosine similarity, zone proximity decay, and valid causal timestamps.",
            "metadata_text": None,
            "timestamp": now_str,
        },
    ]
    db.agent_logs.insert_many(logs)
