"""HTTP API for Kelvin inbox triage.

Render starts this with:
    uvicorn src.api:app --host 0.0.0.0 --port $PORT
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from src.engine import process_inbox, redact_inbox_payload
from src.run import DEFAULT_INPUT, _assert_no_raw_aadhaar, _load_payload

ROOT = Path(__file__).resolve().parent.parent
REPORT_PATH = ROOT / "output" / "triage_report.json"
REDACTED_INBOX_PATH = ROOT / "output" / "client-inbox.redacted.json"

app = FastAPI(
    title="Kelvin Ops Triage API",
    version="1.0.0",
    description="Health and grounded triage endpoints for the Kelvin operator workbench.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET"],
    allow_headers=["*"],
)


def _read_json(path: Path) -> dict:
    if not path.exists():
        raise HTTPException(status_code=503, detail=f"Missing data file: {path.name}")
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def _ensure_outputs() -> None:
    """Build redacted outputs if the snapshot files are not already on disk."""
    if REPORT_PATH.exists() and REDACTED_INBOX_PATH.exists():
        return
    if not DEFAULT_INPUT.exists():
        raise HTTPException(status_code=503, detail="Inbox dataset is missing")
    payload = _load_payload(DEFAULT_INPUT)
    report = process_inbox(payload)
    redacted = redact_inbox_payload(payload)
    _assert_no_raw_aadhaar(json.dumps(report, ensure_ascii=False), payload.get("inbox") or [])
    _assert_no_raw_aadhaar(json.dumps(redacted, ensure_ascii=False), payload.get("inbox") or [])
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    REDACTED_INBOX_PATH.write_text(
        json.dumps(redacted, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


@app.get("/health")
def health() -> dict:
    snapshot = None
    message_count = None
    try:
        _ensure_outputs()
        report = _read_json(REPORT_PATH)
        snapshot = report.get("export_snapshot_time")
        message_count = (report.get("summary") or {}).get("total_messages")
        status = "ok"
    except HTTPException:
        status = "degraded"
    except Exception:  # noqa: BLE001 — health must stay available
        status = "degraded"

    return {
        "status": status,
        "service": "kelvin-ops-triage",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "export_snapshot_time": snapshot,
        "message_count": message_count,
    }


@app.get("/api/triage")
def triage_report() -> dict:
    _ensure_outputs()
    return _read_json(REPORT_PATH)


@app.get("/api/inbox")
def redacted_inbox() -> dict:
    _ensure_outputs()
    return _read_json(REDACTED_INBOX_PATH)
