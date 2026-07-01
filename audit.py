"""
audit.py — persistence for OrganicAI / Provenance Guard.

Three tables, all in one SQLite file (SQLite ships with Python, so there is
nothing to install):

  content       Mutable record of each submission's LATEST state. The appeal
                endpoint flips a row's `status` to "under_review" here.

  audit_log     APPEND-ONLY event stream. Every classification and every appeal
                writes one immutable row. This is the canonical record graders
                read via GET /log. We never UPDATE or DELETE rows here — an
                appeal adds a new "appealed" event rather than editing history.

  certificates  (Stretch: provenance certificate) One row per creator who has
                completed the "verified human" step.

Keeping an append-only audit_log separate from the mutable content table is a
deliberate design choice: the audit trail must be tamper-evident, while the
content's current status naturally changes over time.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone

DB_PATH = "provenance.db"


def _now() -> str:
    """UTC timestamp in ISO-8601 with a trailing Z."""
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    """Create tables if they do not already exist. Safe to call on every boot."""
    with _connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS content (
                content_id          TEXT PRIMARY KEY,
                creator_id          TEXT,
                created_at          TEXT,
                attribution         TEXT,
                confidence          REAL,
                llm_score           REAL,
                stylometric_score   REAL,
                lexical_score       REAL,
                status              TEXT,
                text_preview        TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS audit_log (
                id                  INTEGER PRIMARY KEY AUTOINCREMENT,
                event_type          TEXT,      -- 'classified' | 'appealed'
                content_id          TEXT,
                creator_id          TEXT,
                timestamp           TEXT,
                attribution         TEXT,
                confidence          REAL,
                llm_score           REAL,
                stylometric_score   REAL,
                lexical_score       REAL,
                status              TEXT,
                degraded_mode       INTEGER,
                appeal_reasoning    TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS certificates (
                creator_id          TEXT PRIMARY KEY,
                certificate_id      TEXT,
                issued_at           TEXT,
                method              TEXT
            )
            """
        )


# ---------------------------------------------------------------------------
# Content records
# ---------------------------------------------------------------------------

def create_content_record(creator_id: str, result: dict, text: str) -> str:
    """
    Persist a new submission and return its generated content_id. `result` is
    the dict returned by detection.classify_text().
    """
    content_id = str(uuid.uuid4())
    signals = result["signals"]
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO content VALUES
            (:content_id, :creator_id, :created_at, :attribution, :confidence,
             :llm_score, :stylometric_score, :lexical_score, :status,
             :text_preview)
            """,
            {
                "content_id": content_id,
                "creator_id": creator_id,
                "created_at": _now(),
                "attribution": result["attribution"],
                "confidence": result["confidence"],
                "llm_score": signals["llm_score"],
                "stylometric_score": signals["stylometric_score"],
                "lexical_score": signals["lexical_score"],
                "status": "classified",
                "text_preview": (text[:120] + "…") if len(text) > 120 else text,
            },
        )
    return content_id


def get_content(content_id: str) -> dict | None:
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM content WHERE content_id = ?", (content_id,)
        ).fetchone()
    return dict(row) if row else None


def update_content_status(content_id: str, status: str) -> None:
    with _connect() as conn:
        conn.execute(
            "UPDATE content SET status = ? WHERE content_id = ?",
            (status, content_id),
        )


# ---------------------------------------------------------------------------
# Audit log (append-only)
# ---------------------------------------------------------------------------

def log_classification(content_id: str, creator_id: str, result: dict) -> None:
    """Append a 'classified' event capturing the full decision."""
    signals = result["signals"]
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO audit_log
            (event_type, content_id, creator_id, timestamp, attribution,
             confidence, llm_score, stylometric_score, lexical_score, status,
             degraded_mode, appeal_reasoning)
            VALUES
            ('classified', :content_id, :creator_id, :timestamp, :attribution,
             :confidence, :llm_score, :stylometric_score, :lexical_score,
             :status, :degraded_mode, NULL)
            """,
            {
                "content_id": content_id,
                "creator_id": creator_id,
                "timestamp": _now(),
                "attribution": result["attribution"],
                "confidence": result["confidence"],
                "llm_score": signals["llm_score"],
                "stylometric_score": signals["stylometric_score"],
                "lexical_score": signals["lexical_score"],
                "status": "classified",
                "degraded_mode": 1 if result["scoring"]["degraded_mode"] else 0,
            },
        )


def log_appeal(content_id: str, reasoning: str) -> dict | None:
    """
    Append an 'appealed' event. The event copies the ORIGINAL decision from the
    content record so the appeal is logged alongside the decision it contests
    (as required), and records the appellant's reasoning. Returns the original
    content record, or None if the content_id is unknown.
    """
    original = get_content(content_id)
    if original is None:
        return None

    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO audit_log
            (event_type, content_id, creator_id, timestamp, attribution,
             confidence, llm_score, stylometric_score, lexical_score, status,
             degraded_mode, appeal_reasoning)
            VALUES
            ('appealed', :content_id, :creator_id, :timestamp, :attribution,
             :confidence, :llm_score, :stylometric_score, :lexical_score,
             'under_review', 0, :appeal_reasoning)
            """,
            {
                "content_id": content_id,
                "creator_id": original["creator_id"],
                "timestamp": _now(),
                "attribution": original["attribution"],
                "confidence": original["confidence"],
                "llm_score": original["llm_score"],
                "stylometric_score": original["stylometric_score"],
                "lexical_score": original["lexical_score"],
                "appeal_reasoning": reasoning,
            },
        )
    return original


def read_log(limit: int = 20) -> list[dict]:
    """Return the most recent audit-log events, newest first."""
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    out = []
    for row in rows:
        entry = dict(row)
        entry["degraded_mode"] = bool(entry["degraded_mode"])
        out.append(entry)
    return out


def get_appeal_queue() -> list[dict]:
    """
    What a human reviewer sees: all content currently 'under_review', with the
    most recent appeal reasoning attached. Used by the appeal endpoint's queue
    view.
    """
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM content WHERE status = 'under_review' "
            "ORDER BY created_at DESC"
        ).fetchall()
        queue = []
        for row in rows:
            item = dict(row)
            appeal = conn.execute(
                "SELECT appeal_reasoning, timestamp FROM audit_log "
                "WHERE content_id = ? AND event_type = 'appealed' "
                "ORDER BY id DESC LIMIT 1",
                (item["content_id"],),
            ).fetchone()
            item["appeal_reasoning"] = appeal["appeal_reasoning"] if appeal else None
            item["appealed_at"] = appeal["timestamp"] if appeal else None
            queue.append(item)
    return queue


# ---------------------------------------------------------------------------
# Provenance certificates (stretch feature)
# ---------------------------------------------------------------------------

def create_certificate(creator_id: str, method: str) -> dict:
    """Issue (or re-issue) a 'verified human' certificate for a creator."""
    cert_id = f"VH-{uuid.uuid4().hex[:12].upper()}"
    issued_at = _now()
    with _connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO certificates VALUES (?, ?, ?, ?)",
            (creator_id, cert_id, issued_at, method),
        )
    return {"creator_id": creator_id, "certificate_id": cert_id,
            "issued_at": issued_at, "method": method}


def get_certificate(creator_id: str) -> dict | None:
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM certificates WHERE creator_id = ?", (creator_id,)
        ).fetchone()
    return dict(row) if row else None


# ---------------------------------------------------------------------------
# Analytics (used by the optional dashboard/stats endpoint)
# ---------------------------------------------------------------------------

def get_stats() -> dict:
    """Aggregate counts for a simple analytics view."""
    with _connect() as conn:
        total = conn.execute("SELECT COUNT(*) c FROM content").fetchone()["c"]
        by_attr = {
            r["attribution"]: r["c"]
            for r in conn.execute(
                "SELECT attribution, COUNT(*) c FROM content GROUP BY attribution"
            ).fetchall()
        }
        appeals = conn.execute(
            "SELECT COUNT(*) c FROM audit_log WHERE event_type = 'appealed'"
        ).fetchone()["c"]
        avg_conf = conn.execute(
            "SELECT AVG(confidence) a FROM content"
        ).fetchone()["a"]
        certs = conn.execute(
            "SELECT COUNT(*) c FROM certificates"
        ).fetchone()["c"]

    appeal_rate = (appeals / total) if total else 0.0
    return {
        "total_submissions": total,
        "attribution_breakdown": by_attr,
        "total_appeals": appeals,
        "appeal_rate": round(appeal_rate, 4),
        "average_confidence": round(avg_conf, 4) if avg_conf is not None else None,
        "verified_creators": certs,
    }
