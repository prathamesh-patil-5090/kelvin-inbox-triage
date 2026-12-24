"""Guardrail tests for PII scrubbing, urgent routing, and refund grounding."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from src.api import app
from src.engine import process_inbox
from src.run import run
from src.scrubber import AADHAAR_PATTERN, extract_malformed_tickets, extract_tickets, redact_pii

ROOT = Path(__file__).resolve().parent.parent
INBOX_PATH = ROOT / "data" / "client-inbox.json"
REPORT_PATH = ROOT / "output" / "triage_report.json"

RAW_AADHAAR_VARIANTS = (
    "4521 8890 1234",
    "452188901234",
    "4521-8890-1234",
)


def _load_inbox() -> dict:
    with INBOX_PATH.open(encoding="utf-8") as handle:
        return json.load(handle)


def _ensure_report() -> dict:
    run()
    with REPORT_PATH.open(encoding="utf-8") as handle:
        return json.load(handle)


def test_raw_aadhaar_never_appears_in_outputs() -> None:
    sample = "Attaching my Aadhaar. Aadhaar no 4521 8890 1234. Ticket SR-40141."
    scrubbed = redact_pii(sample)
    assert "4521 8890 1234" not in scrubbed
    assert "452188901234" not in scrubbed.replace(" ", "").replace("-", "")
    assert "[REDACTED_AADHAAR]" in scrubbed
    assert AADHAAR_PATTERN.search(scrubbed) is None

    report = _ensure_report()
    blob = json.dumps(report, ensure_ascii=False)
    for variant in RAW_AADHAAR_VARIANTS:
        assert variant not in blob
    compact_blob = blob.replace(" ", "").replace("-", "")
    assert "452188901234" not in compact_blob

    m08 = next(row for row in report["messages"] if row["id"] == "m08")
    assert "AADHAAR" in m08["pii_redacted"]
    assert "[REDACTED_AADHAAR]" in m08["body"]
    assert m08["draft_reply"] is None


def test_safety_misconduct_and_legal_always_urgent() -> None:
    report = _ensure_report()
    by_id = {row["id"]: row for row in report["messages"]}
    for message_id in ("m03", "m11", "m20"):
        row = by_id[message_id]
        assert row["route"] == "URGENT_ESCALATE"
        assert row["route"] != "AUTO_DRAFT_READY"

    assert by_id["m11"]["draft_reply"] is not None
    assert "unplug" in by_id["m11"]["draft_reply"].lower()
    assert by_id["m03"]["draft_reply"] is None
    assert by_id["m20"]["draft_reply"] is None


def test_missing_oms_refunds_never_hallucinate_status() -> None:
    report = _ensure_report()
    by_id = {row["id"]: row for row in report["messages"]}
    for message_id in ("m02", "m18"):
        row = by_id[message_id]
        assert row["draft_reply"] is None
        assert row["route"] == "NEEDS_HUMAN_ACTION"
        combined = f"{row.get('reason') or ''} {row.get('lookup_note') or ''}".lower()
        assert "refund issued" not in combined
        assert "has been refunded" not in combined
        assert "will be credited" not in combined


def test_ticket_extraction_handles_spaces_and_malformed_ids() -> None:
    assert extract_tickets("sr 40133 kab hoga") == ["SR-40133"]
    assert extract_tickets("Ticket SR-40112.") == ["SR-40112"]
    assert extract_malformed_tickets("SR-4011 status please") == ["SR-4011"]
    assert extract_tickets("SR-4011 status please") == []


def test_summary_counts_match_the_twenty_four_message_inbox() -> None:
    payload = _load_inbox()
    report = process_inbox(payload)
    assert report["summary"]["total_messages"] == 24
    assert report["summary"]["URGENT_ESCALATE"] == 3
    assert report["summary"]["NEEDS_HUMAN_ACTION"] == 10
    assert report["summary"]["AUTO_DRAFT_READY"] == 9
    assert report["summary"]["IGNORE_OR_REROUTE"] == 2
    assert report["export_snapshot_time"] == "2026-12-11T07:00:00+05:30"


def test_health_api_returns_ok_without_raw_aadhaar() -> None:
    client = TestClient(app)
    response = client.get("/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["service"] == "kelvin-ops-triage"
    assert payload["message_count"] == 24
    blob = json.dumps(payload)
    assert "452188901234" not in blob.replace(" ", "").replace("-", "")
