# Note to the Head of Customer Operations

**Kelvin Home Appliances — Inbox Triage Prototype**  
11–14 December 2026 snapshot · 24 messages · field-service export frozen at 07:00 IST on 11 Dec

You asked for unattended auto-replies by Monday so three agents can stop living in the inbox. We built a working prototype that reads every message, masks Aadhaar numbers before anything else runs, joins quoted `SR-` tickets to the 07:00 field-service export, and either drafts a grounded reply or routes the thread to a named owner. Nothing is sent automatically.

**What the Thursday inbox actually contained.** Of 24 messages, 9 can be drafted from ticket product, visit date, and slot (or a pre-booking checklist). 10 need a person: refunds (`KH-77821`, `KH-77960`) with no OMS data in the export; three chase emails on same-day `SR-40112`; a KYC attachment; a cancellation; a truncated ticket `SR-4011`; `SR-40160` missing from the snapshot; and an unassigned fridge ticket. 3 are urgent: a burning microwave, a technician demanding ₹500 cash, and a third repeat leak plus a consumer-forum threat. 2 are not customer mail (vendor invoice, sales pitch).

**Why Monday auto-send is unsafe.** The ticket file is a 07:00 photograph, not live dispatch — `SR-40112` still shows a 10:00–13:00 visit while the customer wrote three times that nobody came. Refund status lives in OMS, which was not in the pack. A template reply on the microwave, the cash demand, or the legal threat would create safety, conduct, and consumer-law exposure. Message `m08` contained a full Aadhaar number; that cannot enter logs, model prompts, or the agent UI.

**Two-week rollout.**  
**Week 1 — Shadow Draft Mode.** Agents work the review queue. The engine drafts and routes; humans edit, approve, or escalate. We measure edit distance, missed urgents, and time-to-first-response.  
**Week 2 — Live CRM/OMS APIs, then graduated auto-send.** Replace the frozen export with live ticket and refund lookups. Only after a clean shadow week, allow auto-send on the narrow `AUTO_DRAFT_READY` class (grounded status + installation checklist), with urgent, refund, KYC, cancellation, and same-day chase remaining human-gated.

We recommend you do not turn on unattended Monday sending. The prototype is ready for your three agents to review all 24 messages beside the 07:00 export.
