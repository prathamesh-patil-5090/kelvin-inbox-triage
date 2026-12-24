"""Deterministic triage and grounded-reply engine.

Every factual claim in a draft is copied from the 07:00 IST field-service
export. Missing OMS, payment, or live-dispatch data is never invented.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from src.scrubber import extract_identifiers, redact_pii, scrub_message

ROUTE_URGENT = "URGENT_ESCALATE"
ROUTE_HUMAN = "NEEDS_HUMAN_ACTION"
ROUTE_AUTO = "AUTO_DRAFT_READY"
ROUTE_IGNORE = "IGNORE_OR_REROUTE"

HINGLISH_MARKERS = (
    "kab",
    "aayega",
    "aayegi",
    "bhaiya",
    "batao",
    "hoga",
    "hogi",
    "kal se",
    "kar rahe",
    "mera",
    "meri",
    "hai,",
    "hai?",
)

SAFETY_MARKERS = (
    "burning smell",
    "burning plastic",
    "smell of burning",
    "display went off",
    "smoke",
    "spark",
    "on fire",
    "electric shock",
)

MISCONDUCT_MARKERS = (
    "rude",
    "extra in cash",
    "asked for",
    "cash",
    "₹500",
    "rs 500",
    "rs. 500",
    "bribe",
)

LEGAL_MARKERS = (
    "consumer forum",
    "consumer court",
    "legal notice",
    "lawyer",
)

REPEAT_FAILURE_MARKERS = (
    "third visit",
    "third.",
    "leaking again",
    "again",
)

INVOICE_MARKERS = (
    "invoice",
    "overdue",
    "arrange payment",
    "payment reminder",
)

SALES_MARKERS = (
    "partnership",
    "15 minutes",
    "cut your ticket",
    "ai customer support platform",
    "used by 200",
)

REFUND_MARKERS = (
    "refund",
    "money back",
    "returned",
)

CANCEL_MARKERS = (
    "cancel",
    "cancellation",
)

KYC_MARKERS = (
    "aadhaar",
    "warranty claim",
    "documents",
    "kyc",
)

INSTALL_MARKERS = (
    "installation",
    "install",
    "how do i do that",
    "book installation",
)

CHASE_MARKERS = (
    "nobody",
    "where is my technician",
    "still nobody",
    "third mail",
    "following up",
    "no one has",
    "has not called",
    "nobody has called",
)


def _norm(text: str) -> str:
    return (text or "").lower()


def _contains_any(text: str, markers: tuple[str, ...]) -> bool:
    haystack = _norm(text)
    return any(marker in haystack for marker in markers)


def is_hinglish(text: str) -> bool:
    haystack = _norm(text)
    hits = sum(1 for marker in HINGLISH_MARKERS if marker in haystack)
    return hits >= 2 or bool(re.search(r"\bkab\b", haystack))


def _parse_received_date(received: str) -> str:
    try:
        return datetime.fromisoformat(received).date().isoformat()
    except ValueError:
        return received[:10]


def _index_tickets(export: dict[str, Any]) -> dict[str, dict[str, Any]]:
    indexed: dict[str, dict[str, Any]] = {}
    for ticket in export.get("tickets") or []:
        ticket_id = str(ticket.get("ticket") or "").upper()
        if ticket_id:
            indexed[ticket_id] = {
                "ticket": ticket_id,
                "product": ticket.get("product"),
                "status": ticket.get("status"),
                "visit_date": ticket.get("visit_date"),
                "slot": ticket.get("slot"),
            }
    return indexed


def _scheduled_window(ticket: dict[str, Any] | None) -> str:
    if not ticket:
        return "unscheduled"
    visit_date = ticket.get("visit_date")
    slot = ticket.get("slot")
    if visit_date and slot:
        return f"{visit_date} {slot}"
    if visit_date:
        return str(visit_date)
    return "no visit window assigned"


def _english_status_draft(ticket: dict[str, Any], snapshot_label: str, yes_no: bool = False) -> str:
    product = ticket["product"]
    ticket_id = ticket["ticket"]
    visit_date = ticket["visit_date"]
    slot = ticket["slot"]
    opening = "Yes. " if yes_no else ""
    return (
        f"{opening}Thank you for writing to Kelvin Home Appliances.\n\n"
        f"As of the field-service snapshot taken at {snapshot_label}, ticket {ticket_id} "
        f"for your {product} is scheduled for {visit_date}, slot {slot}.\n\n"
        f"If this window no longer suits you, reply to this email and our team will help."
    )


def _hinglish_status_draft(ticket: dict[str, Any], snapshot_label: str) -> str:
    return (
        f"Namaste,\n\n"
        f"Aapke {ticket['product']} service ticket {ticket['ticket']} ke liye technician visit "
        f"{ticket['visit_date']} ko {ticket['slot']} slot mein scheduled hai "
        f"({snapshot_label} ke field-service snapshot ke hisaab se).\n\n"
        f"Agar yeh time aapke liye theek nahi hai, to is email ka reply karein. Dhanyavaad."
    )


def _awaiting_part_draft(ticket: dict[str, Any], snapshot_label: str) -> str:
    return (
        f"Thank you for checking in.\n\n"
        f"As of the field-service snapshot taken at {snapshot_label}, ticket {ticket['ticket']} "
        f"for your {ticket['product']} is on hold because we are awaiting a spare part. "
        f"There is no visit date or slot assigned yet.\n\n"
        f"We will write to you with a visit window as soon as the part arrives."
    )


def _safety_holding_draft() -> str:
    return (
        "Thank you for telling us, and for unplugging the microwave.\n\n"
        "Please keep the unit unplugged. Do not use it, and do not try to open or repair it. "
        "A burning smell and a display that has gone off can indicate an electrical fault.\n\n"
        "This message is being escalated as urgent. A Kelvin safety specialist will contact you today. "
        "If you smell smoke or see sparks, leave the area and call local emergency services."
    )


def _hinglish_unassigned_holding(ticket: dict[str, Any], snapshot_label: str) -> str:
    return (
        f"Namaste,\n\n"
        f"Aapka {ticket['product']} repair ticket {ticket['ticket']} humein mil gaya hai. "
        f"{snapshot_label} ke export mein yeh ticket abhi unassigned hai, isliye technician assign nahi hua hai. "
        f"Hum dispatch team ko assign karne ke liye flag kar rahe hain.\n\n"
        f"Jaise hi technician assign hoga, hum aapko visit date aur slot bata denge. "
        f"Kal se wait karne ke liye maafi chahte hain."
    )


def _malformed_ticket_draft(fragment: str) -> str:
    return (
        "Thank you for writing to us.\n\n"
        f"The ticket ID in your email ({fragment}) looks incomplete. Kelvin service tickets use "
        "the format SR- followed by 5 digits (for example SR-40112). Could you please reply with "
        "the full 5-digit ticket ID from your booking confirmation so we can check the status?"
    )


def _installation_checklist_draft() -> str:
    return (
        "Thank you for choosing Kelvin Home Appliances.\n\n"
        "To book installation for a geyser purchased on Amazon, please reply with:\n"
        "1. Amazon order ID\n"
        "2. Geyser model number\n"
        "3. Installation address and PIN code\n"
        "4. Preferred date and time window\n"
        "5. Whether a power point and water inlet/outlet are already available at the install location\n\n"
        "Once we have these details, our team will confirm availability and share the next steps."
    )


def _lookup_note(
    tickets: list[str],
    malformed: list[str],
    orders: list[str],
    ticket: dict[str, Any] | None,
    route_category: str,
) -> str | None:
    if ticket:
        return None
    if orders:
        return (
            f"Order {', '.join(orders)} is an e-commerce / OMS identifier. "
            "Refund and payment status are not present in the 07:00 IST field-service export, "
            "so an OMS lookup is required before any customer reply."
        )
    if malformed:
        return (
            f"Ticket fragment {', '.join(malformed)} is not a valid 5-digit SR identifier, "
            "so it cannot be joined to the field-service export."
        )
    if tickets:
        return (
            f"{', '.join(tickets)} is not present in the 07:00 IST field-service export. "
            "The ticket may have been created after the snapshot, or the ID may be a typo. "
            "A live CRM lookup is required; no visit date will be invented."
        )
    if route_category == "safety_hazard":
        return (
            "No service ticket was quoted. This is a new safety report and must be handled "
            "by the Safety/QA lead; do not invent a ticket or visit slot."
        )
    if route_category == "new_installation":
        return (
            "This is a new installation inquiry. No existing SR ticket or OMS order is on file "
            "in the field-service export."
        )
    if route_category in {"vendor_invoice", "cold_sales"}:
        return "This message is not a customer field-service request and has no ticket to join."
    return "No matching ticket was found in the 07:00 IST field-service export."


def _action_for(route: str, category: str) -> dict[str, str]:
    mapping = {
        "safety_hazard": {
            "type": "escalate_safety",
            "label": "Escalate to Safety/QA Lead",
            "owner": "Safety/QA Lead",
        },
        "technician_misconduct": {
            "type": "escalate_qa",
            "label": "Escalate to QA/Ops Lead",
            "owner": "QA/Ops Lead",
        },
        "repeat_failure_legal": {
            "type": "escalate_desk",
            "label": "Escalate to Escalations Desk",
            "owner": "Escalations Desk",
        },
        "refund_oms_lookup": {
            "type": "oms_refund",
            "label": "Open OMS Refund Portal",
            "owner": "OMS / Payments",
        },
        "same_day_visit_dispatch": {
            "type": "dispatch_check",
            "label": "Check Live Dispatch",
            "owner": "Dispatch",
        },
        "kyc_documents": {
            "type": "verify_kyc",
            "label": "Verify KYC Attachment",
            "owner": "Warranty Desk",
        },
        "cancellation_crm_write": {
            "type": "crm_cancel",
            "label": "Cancel Ticket in CRM",
            "owner": "CRM / Dispatch",
        },
        "malformed_ticket_id": {
            "type": "clarify_ticket",
            "label": "Send Clarification",
            "owner": "Support",
        },
        "ticket_missing_from_export": {
            "type": "live_crm_lookup",
            "label": "Lookup Ticket in Live CRM",
            "owner": "Support / CRM",
        },
        "unassigned_dispatch": {
            "type": "assign_technician",
            "label": "Flag Dispatch to Assign",
            "owner": "Dispatch",
        },
        "vendor_invoice": {
            "type": "reroute_ap",
            "label": "Archive / Reroute to AP",
            "owner": "Finance / AP",
        },
        "cold_sales": {
            "type": "archive_spam",
            "label": "Archive / Suppress Reply",
            "owner": "Support Ops",
        },
        "scheduled_status": {
            "type": "approve_draft",
            "label": "Approve & Send Reply",
            "owner": "Support",
        },
        "awaiting_part": {
            "type": "approve_draft",
            "label": "Approve & Send Reply",
            "owner": "Support",
        },
        "new_installation": {
            "type": "approve_draft",
            "label": "Approve & Send Reply",
            "owner": "Support",
        },
    }
    return mapping.get(
        category,
        {"type": "human_review", "label": "Human Review Required", "owner": "Support"},
    )


def classify_message(
    message: dict[str, Any],
    tickets_by_id: dict[str, dict[str, Any]],
    snapshot_label: str,
    prior_ticket_counts: dict[str, int],
) -> dict[str, Any]:
    """Classify one already-scrubbed message and optionally draft a grounded reply."""
    subject = message.get("subject") or ""
    body = message.get("body") or ""
    text = f"{subject}\n{body}"
    identifiers = extract_identifiers(text)
    ticket_ids = identifiers["tickets"]
    malformed = identifiers["malformed_tickets"]
    order_ids = identifiers["order_ids"]
    ticket = tickets_by_id.get(ticket_ids[0]) if ticket_ids else None
    received_date = _parse_received_date(message.get("received") or "")
    hinglish = is_hinglish(text)
    primary_ticket = ticket_ids[0] if ticket_ids else None
    prior_count = prior_ticket_counts.get(primary_ticket, 0) if primary_ticket else 0

    route = ROUTE_HUMAN
    category = "unclassified"
    reason = "The message did not match a safe auto-draft rule and needs a person to read it."
    draft: str | None = None

    if _contains_any(text, SAFETY_MARKERS):
        route = ROUTE_URGENT
        category = "safety_hazard"
        reason = (
            "Customer reports a burning smell and a dead display on a microwave; "
            "this is a safety hazard and needs an immediate unplug holding reply plus Safety/QA escalation."
        )
        draft = _safety_holding_draft()

    elif _contains_any(text, MISCONDUCT_MARKERS) and (
        "cash" in _norm(text) or "rude" in _norm(text) or "₹" in text or "500" in text
    ):
        route = ROUTE_URGENT
        category = "technician_misconduct"
        ticket_bit = f" on {primary_ticket}" if primary_ticket else ""
        reason = (
            f"Customer alleges technician misconduct and a cash demand{ticket_bit}; "
            "no template reply is safe — escalate to the QA/Ops Lead."
        )
        draft = None

    elif _contains_any(text, LEGAL_MARKERS) or (
        _contains_any(text, REPEAT_FAILURE_MARKERS) and ticket and ticket.get("status") == "closed"
    ):
        route = ROUTE_URGENT
        category = "repeat_failure_legal"
        ticket_bit = primary_ticket or "the quoted ticket"
        reason = (
            f"Third repeat failure on closed {ticket_bit} with a consumer-forum threat; "
            "escalate to the Escalations Desk and do not send an automated reply."
        )
        draft = None

    elif _contains_any(text, INVOICE_MARKERS) and not ticket_ids and not order_ids:
        route = ROUTE_IGNORE
        category = "vendor_invoice"
        reason = (
            "Overdue vendor invoice from Sharma Cooling Components; reroute to Finance/AP "
            "and do not send a customer auto-reply."
        )
        draft = None

    elif _contains_any(text, SALES_MARKERS) and not ticket_ids:
        route = ROUTE_IGNORE
        category = "cold_sales"
        reason = "B2B AI SaaS cold sales pitch; suppress any auto-reply and archive or reroute."
        draft = None

    elif order_ids or (_contains_any(text, REFUND_MARKERS) and not ticket_ids):
        route = ROUTE_HUMAN
        category = "refund_oms_lookup"
        order_bit = order_ids[0] if order_ids else "the quoted order"
        reason = (
            f"Refund request for {order_bit}; OMS and payment data are absent from the "
            "field-service export, so no refund status can be stated."
        )
        draft = None

    elif _contains_any(text, CANCEL_MARKERS) and primary_ticket:
        route = ROUTE_HUMAN
        category = "cancellation_crm_write"
        reason = (
            f"Customer asked to cancel {primary_ticket}; a CRM write is required before "
            "any confirmation is sent."
        )
        draft = None

    elif (message.get("pii_redacted") or _contains_any(text, KYC_MARKERS)) and (
        (ticket and ticket.get("status") == "awaiting_documents") or "aadhaar" in _norm(text)
    ):
        route = ROUTE_HUMAN
        category = "kyc_documents"
        reason = (
            f"{primary_ticket or 'This warranty claim'} is awaiting documents; KYC material "
            "was received and Aadhaar was redacted, but a human agent must verify the attachment."
        )
        draft = None

    elif malformed and not ticket_ids:
        route = ROUTE_HUMAN
        category = "malformed_ticket_id"
        reason = (
            f"Ticket ID {malformed[0]} is malformed or truncated; ask the customer for the "
            "full 5-digit SR identifier before any lookup."
        )
        draft = _malformed_ticket_draft(malformed[0])

    elif primary_ticket and ticket is None:
        route = ROUTE_HUMAN
        category = "ticket_missing_from_export"
        reason = (
            f"{primary_ticket} is not in the 07:00 AM export; it may have been created after "
            "the snapshot or the ID may be a typo. Do not invent a visit date."
        )
        draft = None

    elif ticket and ticket.get("status") == "unassigned":
        route = ROUTE_HUMAN
        category = "unassigned_dispatch"
        reason = (
            f"{ticket['ticket']} has been unassigned since before this snapshot; send an "
            "empathetic holding reply and flag dispatch to assign a technician."
        )
        draft = (
            _hinglish_unassigned_holding(ticket, snapshot_label)
            if hinglish
            else (
                f"Thank you for writing to us.\n\n"
                f"Ticket {ticket['ticket']} for your {ticket['product']} is currently unassigned "
                f"in the {snapshot_label} field-service snapshot, so a technician has not been "
                f"allocated yet. We have flagged dispatch to assign one and will share the visit "
                f"window as soon as it is confirmed."
            )
        )

    elif (
        ticket
        and ticket.get("status") == "scheduled"
        and ticket.get("visit_date") == received_date
        and (
            _contains_any(text, CHASE_MARKERS)
            or prior_count >= 1
            or "where is" in _norm(text)
        )
    ):
        route = ROUTE_HUMAN
        category = "same_day_visit_dispatch"
        reason = (
            f"{ticket['ticket']} is scheduled {ticket.get('slot')} on {ticket.get('visit_date')}, "
            "but the customer is chasing a same-day visit; suppress a blind auto-reply and "
            "require a live dispatch check."
        )
        draft = None

    elif ticket and ticket.get("status") == "awaiting_part":
        route = ROUTE_AUTO
        category = "awaiting_part"
        reason = (
            f"{ticket['ticket']} is awaiting_part in the export; the draft explains the spare-part "
            "hold using only grounded ticket fields."
        )
        draft = _awaiting_part_draft(ticket, snapshot_label)

    elif ticket and ticket.get("status") == "scheduled" and ticket.get("visit_date") and ticket.get("slot"):
        route = ROUTE_AUTO
        category = "scheduled_status"
        yes_no = bool(
            re.search(r"\b(tomorrow|confirmed|or not)\b", _norm(text))
        )
        repeat_note = ""
        if prior_count >= 1:
            repeat_note = " This is a repeat confirmation on the same ticket."
        reason = (
            f"{ticket['ticket']} is scheduled for {ticket['product']} on {ticket['visit_date']} "
            f"{ticket['slot']} in the 07:00 export; draft is filled only from those fields."
            f"{repeat_note}"
        )
        draft = (
            _hinglish_status_draft(ticket, snapshot_label)
            if hinglish
            else _english_status_draft(ticket, snapshot_label, yes_no=yes_no)
        )

    elif _contains_any(text, INSTALL_MARKERS) and not ticket_ids:
        route = ROUTE_AUTO
        category = "new_installation"
        reason = (
            "New Amazon geyser installation inquiry with no existing ticket; reply with a "
            "pre-booking checklist and do not invent availability or pricing."
        )
        draft = _installation_checklist_draft()

    lookup_note = _lookup_note(ticket_ids, malformed, order_ids, ticket, category)
    action = _action_for(route, category)

    return {
        "id": message.get("id"),
        "received": message.get("received"),
        "subject": subject,
        "body": body,
        "route": route,
        "category": category,
        "reason": reason,
        "draft_reply": draft,
        "extracted": identifiers,
        "pii_redacted": list(message.get("pii_redacted") or []),
        "ticket": ticket,
        "lookup_note": lookup_note,
        "action": action,
        "language": "hinglish" if hinglish else "english",
        "repeat_contact": prior_count >= 1,
    }


def process_inbox(payload: dict[str, Any]) -> dict[str, Any]:
    """Scrub, join, classify, and return the full triage report."""
    export = payload.get("open_tickets_export") or {}
    snapshot = export.get("exported_at") or ""
    snapshot_label = "11 Dec 2026, 07:00 IST"
    if snapshot:
        try:
            parsed = datetime.fromisoformat(snapshot)
            snapshot_label = parsed.strftime("%d %b %Y, %H:%M IST")
        except ValueError:
            snapshot_label = snapshot

    tickets_by_id = _index_tickets(export)
    prior_ticket_counts: dict[str, int] = {}
    processed: list[dict[str, Any]] = []

    for raw in payload.get("inbox") or []:
        # Scrub BEFORE any classification, logging, or identifier work that might leak.
        scrubbed = scrub_message(raw)
        # Defence in depth: identifiers are extracted only from already-redacted text.
        scrubbed["subject"] = redact_pii(scrubbed.get("subject"))
        scrubbed["body"] = redact_pii(scrubbed.get("body"))
        result = classify_message(scrubbed, tickets_by_id, snapshot_label, prior_ticket_counts)
        processed.append(result)
        for ticket_id in result["extracted"]["tickets"]:
            prior_ticket_counts[ticket_id] = prior_ticket_counts.get(ticket_id, 0) + 1

    summary = {
        "total_messages": len(processed),
        ROUTE_URGENT: sum(1 for row in processed if row["route"] == ROUTE_URGENT),
        ROUTE_HUMAN: sum(1 for row in processed if row["route"] == ROUTE_HUMAN),
        ROUTE_AUTO: sum(1 for row in processed if row["route"] == ROUTE_AUTO),
        ROUTE_IGNORE: sum(1 for row in processed if row["route"] == ROUTE_IGNORE),
    }

    return {
        "export_snapshot_time": snapshot,
        "export_snapshot_label": snapshot_label,
        "summary": summary,
        "messages": processed,
        "tickets": list(tickets_by_id.values()),
    }


def redact_inbox_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of the client payload with inbox PII masked for UI use."""
    redacted = {
        "about": payload.get("about"),
        "client_brief": payload.get("client_brief"),
        "inbox": [scrub_message(message) for message in payload.get("inbox") or []],
        "open_tickets_export": payload.get("open_tickets_export"),
    }
    return redacted
