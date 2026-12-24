"""Deterministic PII scrubbing and identifier extraction.

Aadhaar numbers are masked before logging, UI rendering, or any downstream
processing. Ticket and order IDs are extracted from the already-scrubbed text.
"""

from __future__ import annotations

import re
from typing import Any

AADHAAR_PATTERN = re.compile(r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}\b")
AADHAAR_TOKEN = "[REDACTED_AADHAAR]"

# SR-40112, sr 40133, SR 40133. Exactly five digits — never pad or guess.
TICKET_PATTERN = re.compile(r"\bSR[\s-]*(\d{5})\b", re.IGNORECASE)

# SR-4011 (truncated) or SR-401122 (too long). Captures the raw fragment.
MALFORMED_TICKET_PATTERN = re.compile(
    r"\bSR[\s-]*(\d{1,4}|\d{6,})\b",
    re.IGNORECASE,
)

ORDER_PATTERN = re.compile(r"\bKH[\s-]*(\d{5})\b", re.IGNORECASE)


def redact_pii(text: str | None) -> str:
    """Return text with every 12-digit Aadhaar-format number masked."""
    if not text:
        return ""
    return AADHAAR_PATTERN.sub(AADHAAR_TOKEN, text)


def find_aadhaar_spans(text: str | None) -> list[str]:
    """Return raw Aadhaar matches (for tests / audit only — never log these)."""
    if not text:
        return []
    return AADHAAR_PATTERN.findall(text)


def scrub_message(message: dict[str, Any]) -> dict[str, Any]:
    """Copy a message with subject and body scrubbed. Original dict is not mutated."""
    subject = message.get("subject") or ""
    body = message.get("body") or ""
    combined = f"{subject}\n{body}"
    pii_flags: list[str] = []
    if AADHAAR_PATTERN.search(combined):
        pii_flags.append("AADHAAR")

    scrubbed = dict(message)
    scrubbed["subject"] = redact_pii(subject)
    scrubbed["body"] = redact_pii(body)
    scrubbed["pii_redacted"] = pii_flags
    return scrubbed


def extract_tickets(text: str | None) -> list[str]:
    """Return unique normalized 5-digit tickets, e.g. ['SR-40133']."""
    if not text:
        return []
    seen: list[str] = []
    for digits in TICKET_PATTERN.findall(text):
        ticket_id = f"SR-{digits}"
        if ticket_id not in seen:
            seen.append(ticket_id)
    return seen


def extract_malformed_tickets(text: str | None) -> list[str]:
    """Return truncated or over-long SR fragments that are not 5-digit IDs."""
    if not text:
        return []
    seen: list[str] = []
    for digits in MALFORMED_TICKET_PATTERN.findall(text):
        fragment = f"SR-{digits}"
        if fragment not in seen:
            seen.append(fragment)
    return seen


def extract_order_ids(text: str | None) -> list[str]:
    """Return unique normalized e-commerce order IDs, e.g. ['KH-77821']."""
    if not text:
        return []
    seen: list[str] = []
    for digits in ORDER_PATTERN.findall(text):
        order_id = f"KH-{digits}"
        if order_id not in seen:
            seen.append(order_id)
    return seen


def extract_identifiers(text: str | None) -> dict[str, list[str]]:
    """Extract tickets, malformed tickets, and order IDs from scrubbed text."""
    return {
        "tickets": extract_tickets(text),
        "malformed_tickets": extract_malformed_tickets(text),
        "order_ids": extract_order_ids(text),
    }
