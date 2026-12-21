"""Screen an audit population and build a bounded, reproducible human worklist."""
from collections import Counter, defaultdict
from hashlib import sha256

from audit import POLICY, REVIEW, evaluate

MAX_POPULATION = 10000
DEMO_SIZE = 3000


def quality_findings(ticket, window_start=None):
    findings = evaluate(ticket, use_model=False, window_start=window_start)
    if ticket.get("state", "").casefold() in {"open", "new", "in progress", "on hold", "pending"}:
        resolution = findings[-1]
        resolution.update(suggested="Not applicable", reason="The incident is still open.")
    return findings


def selection_plan(tickets, sample_size, exception_size, seed):
    strata, scored, screened = defaultdict(list), [], Counter()
    check_counts = defaultdict(Counter)
    for ticket in tickets:
        ticket_id = ticket["id"]
        queue = ticket.get("current_team") or "Unassigned / unknown"
        findings = quality_findings(ticket)
        failures = [f["check"] for f in findings if f["suggested"] == "Fail"]
        uncertain = [f["check"] for f in findings if f["suggested"] == REVIEW]
        for finding in findings:
            check_counts[finding["check"]][finding["suggested"]] += 1
        fingerprint = sha256(f"{seed}\0{ticket_id}".encode()).hexdigest()
        entry = {"id": ticket_id, "queue": queue, "findings": findings,
                 "failures": failures, "uncertain": uncertain, "hash": fingerprint,
                 "high_priority": ticket.get("priority", "").upper() in {"P1", "P2"}}
        strata[queue].append(entry)
        scored.append(entry)
        if failures or uncertain:
            screened["flagged"] += 1
    # Allocate round-robin across queues. Within each queue, select by seeded hash.
    queues = [iter(sorted(group, key=lambda item: item["hash"])) for _, group in sorted(
        strata.items(), key=lambda pair: (min(row["hash"] for row in pair[1]), pair[0]))]
    sample = []
    while queues and len(sample) < sample_size:
        remaining = []
        for queue in queues:
            entry = next(queue, None)
            if entry is not None and len(sample) < sample_size:
                sample.append(entry)
                remaining.append(queue)
        queues = remaining
    sample_ids = {item["id"] for item in sample}
    exceptions = sorted(
        (item for item in scored if item["id"] not in sample_ids and (item["failures"] or item["uncertain"])),
        key=lambda item: (-item["high_priority"], -len(item["failures"]), -len(item["uncertain"]), item["hash"]),
    )[:exception_size]
    selected_flagged = sum(bool(item["failures"] or item["uncertain"]) for item in exceptions + sample)
    metadata = {}
    for lane, entries in (("Targeted exception", exceptions), ("Independent sample", sample)):
        for entry in entries:
            metadata[entry["id"]] = {key: entry[key] for key in ("queue", "failures", "uncertain", "high_priority")}
            metadata[entry["id"]]["lane"] = lane
    coverage = {
        "population": len(tickets), "flagged": screened["flagged"],
        "flagged_unselected": screened["flagged"] - selected_flagged,
        "sample": len(sample), "exceptions": len(exceptions), "seed": seed, "tickets": metadata,
        "strata": {queue: {"screened": len(items), "sampled": sum(item["id"] in sample_ids for item in items)}
                   for queue, items in sorted(strata.items())},
        "checks": {check: dict(check_counts[check]) for check in POLICY},
    }
    return [finding for entry in exceptions + sample for finding in entry["findings"]], coverage


def outstanding(finding):
    return finding["suggested"] not in {"Pass", "Not applicable"} and "final" not in finding


def demo_population(rows):
    return [dict(rows[i % len(rows)], id=f"SYN-{i + 1:05d}") for i in range(DEMO_SIZE)]
