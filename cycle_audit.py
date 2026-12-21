"""Synthetic scheduled audit and report-level sign-off."""
from collections import Counter, defaultdict
from datetime import datetime, timedelta

from audit import POLICY, REVIEW, timestamp
from audit_plan import demo_population, quality_findings

START = datetime(2026, 11, 1)
END = START + timedelta(days=30)
OUTCOMES = ("Pass", "Fail", "Insufficient evidence", "Needs judgement", "Not applicable")
INITIAL = {"Logging", "Priority", "Category", "First assignment"}


def cycle_tickets(rows):
    for index, ticket in enumerate(demo_population(rows)):
        offset = timedelta(days=(index // len(rows)) % 27 - 4)
        def shifted(value):
            return (timestamp(value) + offset).isoformat(timespec="minutes")

        for field in ("opened_at", "closed_at"):
            if ticket.get(field):
                ticket[field] = shifted(ticket[field])
        notes = []
        for line in ticket["notes"].split("|"):
            if not line:
                continue
            parts = line.split("~", 2)
            try:
                parts[0] = shifted(parts[0])
            except ValueError:
                pass  # Preserve malformed evidence for the evaluator to flag.
            notes.append("~".join(parts))
        ticket["notes"] = "|".join(notes)
        ticket["audit_at"] = END.isoformat(timespec="minutes")
        if not ticket["closed_at"] or timestamp(ticket["closed_at"]) >= START:
            yield ticket


def cycle_report(rows):
    findings = []
    counts = defaultdict(Counter)
    examples = {}
    population = carryovers = 0
    for ticket in cycle_tickets(rows):
        population += 1
        carryover = timestamp(ticket["opened_at"]) < START
        carryovers += carryover
        for finding in quality_findings(ticket, window_start=START):
            check, outcome = finding["check"], finding["suggested"]
            if carryover and check in INITIAL:
                finding.update(suggested="Not applicable", reason="Opened before this audit window.")
            elif outcome == REVIEW:
                missing = (check in {"First assignment", "Status", "Work notes"}
                           or (check == "Priority" and not (ticket["priority"] and ticket["impact"]))
                           or (check == "Category" and not ticket["category"]))
                finding["suggested"] = "Insufficient evidence" if missing else "Needs judgement"
            findings.append(finding)
            counts[check][finding["suggested"]] += 1
            outcome = finding["suggested"]
            if outcome not in {"Pass", "Not applicable"}:
                examples.setdefault((check, outcome), finding)

    return {
        "start": START.date().isoformat(), "end": END.date().isoformat(),
        "population": population, "carryovers": carryovers,
        "checks": {name: counts[name] for name in POLICY}, "outcomes": OUTCOMES,
        "findings": findings, "examples": list(examples.values()),
    }
