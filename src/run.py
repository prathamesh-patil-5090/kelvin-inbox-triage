"""Run the Kelvin inbox triage pipeline and write grounded outputs.

Usage:
    python -m src.run
"""

from __future__ import annotations

import json
import logging
import shutil
import sys
from pathlib import Path

from src.engine import process_inbox, redact_inbox_payload
from src.scrubber import redact_pii

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_INPUT = ROOT / "data" / "client-inbox.json"
DEFAULT_OUTPUT = ROOT / "output" / "triage_report.json"
REDACTED_INBOX = ROOT / "output" / "client-inbox.redacted.json"
DASHBOARD_PUBLIC = ROOT / "dashboard" / "public"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
logger = logging.getLogger("kelvin.triage")


def _load_payload(path: Path) -> dict:
    with path.open(encoding="utf-8-sig") as handle:
        return json.load(handle)


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def _assert_no_raw_aadhaar(blob: str, source_messages: list[dict]) -> None:
    from src.scrubber import AADHAAR_PATTERN

    for message in source_messages:
        raw = f"{message.get('subject') or ''}\n{message.get('body') or ''}"
        for match in AADHAAR_PATTERN.findall(raw):
            compact = match.replace(" ", "").replace("-", "")
            if match in blob or compact in blob.replace(" ", "").replace("-", ""):
                raise RuntimeError(
                    "Raw Aadhaar digits leaked into a pipeline output. Aborting write."
                )


def run(input_path: Path = DEFAULT_INPUT, output_path: Path = DEFAULT_OUTPUT) -> dict:
    if not input_path.exists():
        raise FileNotFoundError(f"Inbox dataset not found: {input_path}")

    payload = _load_payload(input_path)
    inbox = payload.get("inbox") or []

    # Log only after redaction. Never emit raw bodies.
    for message in inbox:
        safe_subject = redact_pii(message.get("subject") or "")
        logger.info("Queued %s | %s", message.get("id"), safe_subject)

    report = process_inbox(payload)
    redacted_inbox = redact_inbox_payload(payload)

    report_blob = json.dumps(report, ensure_ascii=False)
    inbox_blob = json.dumps(redacted_inbox, ensure_ascii=False)
    _assert_no_raw_aadhaar(report_blob, inbox)
    _assert_no_raw_aadhaar(inbox_blob, inbox)

    _write_json(output_path, report)
    _write_json(REDACTED_INBOX, redacted_inbox)

    if DASHBOARD_PUBLIC.exists():
        DASHBOARD_PUBLIC.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(output_path, DASHBOARD_PUBLIC / "triage_report.json")
        shutil.copyfile(REDACTED_INBOX, DASHBOARD_PUBLIC / "client-inbox.json")

    summary = report["summary"]
    logger.info(
        "Wrote %s | total=%s urgent=%s human=%s auto=%s reroute=%s",
        output_path,
        summary["total_messages"],
        summary["URGENT_ESCALATE"],
        summary["NEEDS_HUMAN_ACTION"],
        summary["AUTO_DRAFT_READY"],
        summary["IGNORE_OR_REROUTE"],
    )
    return report


def main(argv: list[str] | None = None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    input_path = Path(argv[0]) if argv else DEFAULT_INPUT
    try:
        report = run(input_path=input_path)
    except Exception as exc:  # noqa: BLE001 — CLI surface
        logger.error("%s", exc)
        return 1

    summary = report["summary"]
    print(
        f"Processed {summary['total_messages']} messages -> {DEFAULT_OUTPUT}\n"
        f"  URGENT_ESCALATE     {summary['URGENT_ESCALATE']}\n"
        f"  NEEDS_HUMAN_ACTION  {summary['NEEDS_HUMAN_ACTION']}\n"
        f"  AUTO_DRAFT_READY    {summary['AUTO_DRAFT_READY']}\n"
        f"  IGNORE_OR_REROUTE   {summary['IGNORE_OR_REROUTE']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
