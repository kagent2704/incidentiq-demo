"""Monthly service-quality metrics derived from the selected incident batch."""
from collections import Counter, defaultdict
from math import isfinite

from audit import timestamp

AGEING_HOURS = 120
SLA_STATES = ("Met", "Breached", "At risk", "In progress", "Unknown")


def sla_record(ticket, kind):
    def read(field):
        return ticket.get(f"{kind}_{field}", "")

    status = read("sla").casefold()
    target, elapsed, pause = read("target_h"), read("elapsed_h"), read("pause_h")
    result = {"kind": kind.title(), "status": "Unknown", "target": target, "elapsed": elapsed,
              "pause": pause, "note": read("sla_evidence") or "No exported SLA event evidence."}
    try:
        values = [float(target), float(elapsed), float(pause or 0)]
        if not all(isfinite(n) and n >= 0 for n in values) or values[0] == 0:
            raise ValueError
    except ValueError:
        return result
    mapped = {state.casefold(): state for state in SLA_STATES}
    result["status"] = mapped.get(status, "Unknown")
    # The SLA export owns elapsed time and the final status. Flag contradictory records.
    if (status == "met" and values[1] > values[0]) or (status != "breached" and
            status in {"at risk", "in progress"} and values[1] > values[0]):
        result["status"] = "Unknown"
        result["note"] += " Exported status conflicts with elapsed time."
    return result


def incident_metrics(ticket):
    state = ticket.get("state", "").casefold()
    backlog = state in {"open", "in progress", "on hold", "work in progress", "pending", "new"}
    age = None
    if backlog:
        try:
            hours = (timestamp(ticket["audit_at"]) - timestamp(ticket["opened_at"])).total_seconds() / 3600
            age = round(hours, 1) if hours >= 0 else None
        except (KeyError, ValueError):
            pass
    return {"id": ticket["id"], "queue": ticket.get("current_team") or "Unassigned / unknown",
            "state": state or "unknown", "backlog": backlog, "age": age,
            "ageing": age is not None and age >= AGEING_HOURS,
            "sla": [sla_record(ticket, kind) for kind in ("response", "resolution")]}


def severity_counts(records):
    states = Counter(record["status"] for record in records)
    states["decided"] = states["Met"] + states["Breached"]
    return states


def summarize(audit):
    incidents = audit.get("incidents", [])
    queues = defaultdict(list)
    for incident in incidents:
        queues[incident["queue"]].append(incident)
    confirmed = [entry for entry in audit["findings"] if entry.get("final") == "Fail"]
    candidates = [entry for entry in audit["findings"] if entry.get("final", entry["suggested"]) == "Fail"]

    def patterns(findings, minimum=2):
        groups = defaultdict(set)
        for finding in findings:
            groups[finding["check"]].add(finding["incident"])
        return {name: sorted(ids) for name, ids in groups.items() if len(ids) >= minimum}

    queue_patterns = defaultdict(list)
    queue_by_id = {item["id"]: item["queue"] for item in incidents}
    for finding in candidates:
        queue_patterns[queue_by_id.get(finding["incident"])].append(finding)

    return {
        "sla": {kind: severity_counts(row for item in incidents for row in item["sla"] if row["kind"] == kind)
                for kind in ("Response", "Resolution")},
        "ageing": [item for item in incidents if item["ageing"]],
        "queues": [
            {"name": name, "tickets": items, "backlog": sum(item["backlog"] for item in items),
             "ageing": sum(item["ageing"] for item in items),
             "response": severity_counts(item["sla"][0] for item in items),
             "resolution": severity_counts(item["sla"][1] for item in items),
             "patterns": patterns(queue_patterns[name])}
            for name, items in sorted(queues.items())
        ],
        "patterns": patterns(candidates), "confirmed_patterns": patterns(confirmed),
        "confirmed_by_check": patterns(confirmed, minimum=1),
        "confirmed": len(confirmed), "ageing_hours": AGEING_HOURS,
    }
