# Kelvin Home Appliances — Inbox Triage & Grounded Reply Prototype

Deterministic inbox triage for Kelvin’s support desk. The engine scrubs Aadhaar PII, extracts service tickets and order IDs, joins tickets to the 07:00 IST field-service export, and writes a review report. An operator workbench lets three agents inspect, edit, and approve drafts. **Nothing is emailed automatically.**

## What you get

| Path | Role |
| --- | --- |
| `data/client-inbox.json` | Thursday inbox (24 messages) + ticket export |
| `src/scrubber.py` | Aadhaar mask + `SR-` / `KH-` extraction |
| `src/engine.py` | Join, classify, grounded drafts |
| `src/run.py` | CLI: `python -m src.run` |
| `output/triage_report.json` | Routes, reasons, drafts, ticket context |
| `output/client-inbox.redacted.json` | Inbox copy safe for the UI |
| `dashboard/` | Operator triage workbench |
| `tests/test_guardrails.py` | PII, urgent-route, and refund guardrails |
| `CLIENT_NOTE.md` | One-page note for Customer Operations |

## Setup

Python 3.10+ and Node 18+ .

```bash
# Backend
python -m pip install -r requirements.txt
python -m src.run
python -m pytest -v

# Dashboard
cd dashboard
npm install
npm run dev
```

`python -m src.run` writes `output/triage_report.json` and copies the report plus a **redacted** inbox into `dashboard/public/` so the UI never loads the raw Aadhaar in `m08`.

Health and data API:

```bash
python -m pip install -r requirements.txt
python -m src.run
uvicorn src.api:app --reload --port 8000
```

- `GET /health` — service status, snapshot time, message count
- `GET /api/triage` — grounded triage report
- `GET /api/inbox` — redacted inbox + ticket export

Open the Vite URL (usually `http://localhost:5173`). Use the header filters or Up/Down to walk the 24-message queue.

## Architecture

```
client-inbox.json
        │
        ▼
  scrubber.redact_pii          ← Aadhaar masked first
        │
        ▼
  extract SR-##### / KH-#####  ← SR-4011 flagged malformed; "sr 40133" → SR-40133
        │
        ▼
  join open_tickets_export     ← snapshot 2026-12-11T07:00:00+05:30 only
        │
        ▼
  deterministic routes
    URGENT_ESCALATE     safety, misconduct, legal / repeat failure
    NEEDS_HUMAN_ACTION  refunds, same-day chase, KYC, cancel, bad/missing ticket, unassigned
    AUTO_DRAFT_READY    scheduled status, awaiting part, new install checklist
    IGNORE_OR_REROUTE   vendor invoice, cold sales
        │
        ▼
  output/triage_report.json  →  operator workbench (human approve / escalate)
```

Rules are ordered and fail closed: if a fact is not in the export, the draft is withheld. Dates, products, and slots in replies are copied from the ticket row. Refund amounts, live technician GPS, and post-snapshot tickets are never invented.

### Routing on this inbox

- **Urgent (3):** `m11` safety holding draft; `m20` cash demand, no draft; `m03` repeat leak + consumer forum, no draft.
- **Human (10):** `m02`/`m18` OMS refunds; `m01`/`m07`/`m15` same-day `SR-40112`; `m08` KYC; `m13` cancel; `m14` malformed ID (clarification draft); `m21` `SR-40160` missing; `m04` unassigned + Hinglish holding draft.
- **Auto-draft (9):** `m05`, `m09`, `m12`, `m17`, `m19`, `m22`, `m24`, `m10`, plus `m23` installation checklist.
- **Reroute (2):** `m06` Finance/AP; `m16` suppress sales pitch.

## Cost at 1,800 emails / week

Volume: 1,800 × 4.3 ≈ **7,740 emails / month**.

This prototype is fully deterministic (regex + export join + templates), so the sample run costs **$0 in LLM spend**. A production path that uses a small model only for language detection / draft polish, with rules still owning routing, looks like this:

| Item | Assumption | Monthly |
| --- | --- | --- |
| LLM | 7,740 emails × ~800 tokens in/out on a small model | **$1.25 – $7.50** |
| App infra | Single small VM or container + object storage + logs | **$15 – $25** |
| **Total** | Human agents remain in the loop | **~$16 – $33 / month** |

The expensive part is still agent time on the  human-gated classes, which is the point: those threads are unsafe to auto-send.

## Human-in-the-loop edit-diff trust workflow

1. Engine writes a draft (or blocks the reply).
2. Agent reads the customer mail, the 07:00 ticket row, and the reason.
3. Agent edits the draft in the composer. The workbench keeps the original draft and the edited text.
4. On approve, store `{message_id, original_draft, edited_draft, route, agent, timestamp}`.
5. Compute edit distance / token diff. Low-edit `AUTO_DRAFT_READY` threads are candidates for later auto-send.
6. Any edit on a safety, refund, KYC, or same-day chase thread is a signal the class must stay human-gated.
7. After a shadow week with zero missed urgents and stable low edit rates on status drafts, graduate only that narrow class.

Until live CRM and OMS APIs replace the frozen export, treat every approval as a human send.
