from __future__ import annotations

import logging
import os
from collections.abc import Generator
from pathlib import Path
from typing import Any

import mongomock
from dotenv import load_dotenv
from pymongo import ASCENDING, DESCENDING, MongoClient
from pymongo.database import Database
from pymongo.errors import PyMongoError

_BACKEND_ENV = Path(__file__).resolve().parent / ".env"
_ROOT_ENV = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(_BACKEND_ENV)
load_dotenv(_ROOT_ENV, override=False)

logger = logging.getLogger("findback.database")

_client: Any = None
_db_mode: str = "mongodb"


def get_mongo_client() -> Any:
    """Return a lazily-initialized PyMongo client, falling back to mongomock if unreachable."""
    global _client, _db_mode
    if _client is None:
        uri = os.getenv("MONGODB_URI", "mongodb://localhost:27017").strip()
        candidate = MongoClient(uri, serverSelectionTimeoutMS=2500)
        try:
            candidate.admin.command("ping")
            _client = candidate
            _db_mode = "mongodb"
        except PyMongoError as exc:
            candidate.close()
            logger.warning(
                "MongoDB unreachable at %s (%s). Falling back to in-memory mongomock store.",
                uri,
                exc,
            )
            _client = mongomock.MongoClient()
            _db_mode = "in-memory-fallback"
    return _client


def get_db_mode() -> str:
    """Return active database backend mode ('mongodb' or 'in-memory-fallback')."""
    get_mongo_client()
    return _db_mode


def get_database() -> Database[Any]:
    """Return the configured MongoDB database instance."""
    db_name = os.getenv("MONGODB_DB_NAME", "findback_ai").strip() or "findback_ai"
    return get_mongo_client()[db_name]


def init_db(db: Database[Any] | None = None) -> None:
    """Ensure required MongoDB indexes exist."""
    target_db = db if db is not None else get_database()
    target_db.items.create_index([("id", ASCENDING)], unique=True)
    target_db.items.create_index([("type", ASCENDING), ("status", ASCENDING)])
    target_db.items.create_index([("created_at", DESCENDING)])
    target_db.matches.create_index([("id", ASCENDING)], unique=True)
    target_db.matches.create_index([("confidence_score", DESCENDING)])
    target_db.verification_sessions.create_index(
        [("item_id", ASCENDING), ("claimant_key", ASCENDING)],
        unique=True,
    )
    target_db.agent_logs.create_index([("id", DESCENDING)], unique=True)
    target_db.users.create_index([("email", ASCENDING)], unique=True)
    target_db.users.create_index([("roll_number", ASCENDING)], unique=True)


def close_db() -> None:
    """Close the MongoDB client connection on shutdown."""
    global _client
    if _client is not None:
        _client.close()
        _client = None


def get_db() -> Generator[Database[Any], None, None]:
    """FastAPI dependency yielding the active MongoDB database."""
    yield get_database()
