"""Local IncidentIQ audit and reviewer UI."""
import io
import json
import os
import sqlite3
import uuid
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from flask import Flask, abort, redirect, render_template, request, send_file, url_for
from itsdangerous import BadData, URLSafeTimedSerializer
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from audit import REVIEW, VERSION, evaluate, read_batch
from audit_plan import DEMO_SIZE, MAX_POPULATION, demo_population, outstanding, selection_plan
from context_engine import contextualize
from cycle_audit import cycle_report
from investigation import investigate
from service_quality import SLA_STATES, incident_metrics, summarize

ROOT = Path(__file__).resolve().parent
app = Flask(__name__)
app.config.update(MAX_CONTENT_LENGTH=10 * 1024 * 1024, MAX_FORM_MEMORY_SIZE=512 * 1024, DATABASE=ROOT / "incidentiq.db")
HOSTED = os.getenv("VERCEL") == "1"
DECISIONS = {"Approve", "Reject", "Pass", "Fail", REVIEW, "Approve action"}


def connect():
    db = sqlite3.connect(app.config["DATABASE"])
    db.execute("CREATE TABLE IF NOT EXISTS audit (id TEXT PRIMARY KEY, data TEXT NOT NULL)")
    return db


def load(db, audit_id):
    row = db.execute("SELECT data FROM audit WHERE id = ?", (audit_id,)).fetchone()
    if row is None:
        abort(404)
    return json.loads(row[0])


@app.context_processor
def deployment_context():
    return {"hosted": HOSTED, "gateway_configured": bool(os.getenv("INCIDENTIQ_MODEL_URL") and os.getenv("INCIDENTIQ_MODEL"))}


def sample_text():
    return (ROOT / "sample.csv").read_text(encoding="utf-8-sig")


def new_audit(tickets, source, month="", service="", use_model=True):
    gateway = use_model and bool(os.getenv("INCIDENTIQ_MODEL_URL") and os.getenv("INCIDENTIQ_MODEL"))
    mode = "Offline rules and heuristics"
    ollama = use_model and not HOSTED and not gateway and os.getenv("INCIDENTIQ_OLLAMA_MODEL")
    findings = [finding for ticket in tickets for finding in evaluate(ticket, use_model=bool(ollama))]
    if gateway:
        mode = contextualize(tickets, findings)
    elif ollama:
        mode = f"{ollama} · local model"
    return {"findings": findings, "incidents": [incident_metrics(t) for t in tickets],
            "count": len(tickets), "version": VERSION, "source": source, "month": month,
            "service": service, "model": mode,
            "created": datetime.now(timezone.utc).isoformat(timespec="seconds")}


def signer():
    secret = os.getenv("INCIDENTIQ_STATE_SECRET")
    return URLSafeTimedSerializer(secret, salt="incidentiq-audit") if secret else None


@app.after_request
def enable_browser_inference(response):
    if response.mimetype == "text/html":
        response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
        response.headers["Cross-Origin-Embedder-Policy"] = "require-corp"
    return response


@app.get("/")
def home():
    return render_template("quality_home.html", demo_size=DEMO_SIZE)


@app.route("/audit-cycle", methods=["GET", "POST"])
def audit_cycle():
    report = cycle_report(read_batch(io.StringIO(sample_text()), "", ""))
    if request.method == "GET":
        return render_template("cycle_report.html", report=report, version=VERSION)

    note = request.form.get("review_note", "").strip()
    if request.form.get("reviewed") != "yes" or len(note) > 500:
        return render_template("cycle_report.html", report=report, version=VERSION,
                               note=note[:500], error="Confirm the report review and limit notes to 500 characters."), 400
    return cycle_workbook(report, note)


def cycle_workbook(report, note):
    workbook = Workbook()
    summary = workbook.active
    summary.title = "Audit report"
    summary.append(["30-day incident quality audit", "Synthetic simulation"])
    summary.append(["Window, UTC (end exclusive)", f"{report['start']} to {report['end']}"])
    summary.append(["Policy", VERSION])
    summary.append(["Incidents screened", report["population"]])
    summary.append(["Carryovers", report["carryovers"]])
    summary.append(["Report review", "Acknowledged for export. Ticket-level outcomes remain automated."])
    summary.append(["Review recorded (UTC)", datetime.now(timezone.utc).isoformat(timespec="seconds")])
    summary.append(["Report-level note", note])
    summary.append([])
    summary.append(["Check", *report["outcomes"]])
    for check, counts in report["checks"].items():
        summary.append([check, *(counts[outcome] for outcome in report["outcomes"])])
    evidence = workbook.create_sheet("Check evidence")
    evidence.append(["Incident", "Check", "Outcome", "Rule", "Evidence", "Reason"])
    for finding in report["findings"]:
        evidence.append([finding[key] for key in ("incident", "check", "suggested", "rule", "evidence", "reason")])
    for sheet, widths, headers in (
        (summary, [42, 33, 17, 26, 24, 22], {1, 10}),
        (evidence, [18, 21, 24, 52, 85, 55], {1}),
    ):
        for index, width in enumerate(widths, 1):
            sheet.column_dimensions[get_column_letter(index)].width = width
        for row in sheet.iter_rows():
            for cell in row:
                if isinstance(cell.value, str):
                    cell.data_type = "s"
                cell.alignment = Alignment(vertical="top", wrap_text=True)
                if cell.row in headers:
                    cell.font = Font(color="FFFFFF", bold=True)
                    cell.fill = PatternFill("solid", fgColor="163744")
            if sheet is evidence:
                sheet.row_dimensions[row[0].row].height = 55 if row[0].row > 1 else 26
        sheet.freeze_panes = "B11" if sheet is summary else "C2"
    for row, height in ((2, 31), (6, 48), (7, 30), (8, 115), (10, 31)):
        summary.row_dimensions[row].height = height
    evidence.auto_filter.ref = evidence.dimensions
    output = io.BytesIO()
    workbook.save(output)
    output.seek(0)
    return send_file(output, as_attachment=True,
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                     download_name=f"IncidentIQ_Audit_{report['start']}.xlsx")


@app.get("/workspace")
def workspace():
    return render_template("index.html")


def audit_budget(source):
    sample = int(source.get("sample_size", 12))
    exceptions = int(source.get("exception_size", 12))
    if not (1 <= sample <= 20 and 0 <= exceptions <= 20):
        raise ValueError("Choose 1–20 sampled tickets and 0–20 targeted exceptions.")
    return sample, exceptions


def planned_audit(tickets, source, month, service, sample, exceptions, seed):
    findings, coverage = selection_plan(tickets, sample, exceptions, seed)
    return {"findings": findings, "count": len(coverage["tickets"]), "coverage": coverage,
            "version": VERSION, "source": source, "month": month, "service": service,
            "model": "Rules and heuristics", "ticket_reviewed": {}}


@app.post("/quality")
def start_quality():
    synthetic = request.form.get("source") == "population"
    try:
        sample, exceptions = audit_budget(request.form)
        month = request.form.get("month", "").strip()
        if month:
            datetime.strptime(month, "%Y-%m")
        service = request.form.get("service", "").strip()[:100]
        if synthetic:
            tickets = demo_population(read_batch(io.StringIO(sample_text()), "", ""))
            source = "Synthetic 3,000-incident population"
            month, service = "", ""
        else:
            if HOSTED:
                raise ValueError("The hosted population audit uses the built-in synthetic data.")
            upload = request.files.get("file")
            if not upload or not upload.filename.lower().endswith(".csv"):
                raise ValueError("Choose an incident CSV.")
            tickets = read_batch(io.StringIO(upload.read().decode("utf-8-sig")), month, service, MAX_POPULATION)
            source = Path(upload.filename).name[:160]
    except (ValueError, TypeError) as error:
        return render_template("quality_home.html", demo_size=DEMO_SIZE, error=str(error)), 400
    seed = uuid.uuid4().hex
    audit = planned_audit(tickets, source, month, service, sample, exceptions, seed)
    if not HOSTED and request.form.get("contextual") == "yes" and os.getenv("INCIDENTIQ_MODEL_URL") and os.getenv("INCIDENTIQ_MODEL"):
        selected = {ticket["id"]: ticket for ticket in tickets if ticket["id"] in audit["coverage"]["tickets"]}
        batches = []
        for start in range(0, len(audit["findings"]), 42):
            findings = audit["findings"][start:start + 42]
            ids = dict.fromkeys(finding["incident"] for finding in findings)
            batches.append(contextualize([selected[ticket] for ticket in ids], findings))
        audit["model"] = "Contextual checks on selected tickets · " + " / ".join(batches)
    if HOSTED:
        return dashboard("sample", audit, state={"quality": True, "seed": seed,
                                                "sample_size": sample, "exception_size": exceptions})
    return save_new_audit(audit)


def save_new_audit(audit):
    audit_id = uuid.uuid4().hex
    with closing(connect()) as db, db:
        db.execute("INSERT INTO audit VALUES (?, ?)", (audit_id, json.dumps(audit)))
    return redirect(url_for("view", audit_id=audit_id), 303)


@app.get("/sample.csv")
def sample_csv():
    return send_file(ROOT / "sample.csv", as_attachment=True, download_name="IncidentIQ_Synthetic_Example.csv")


@app.get("/challenge.csv")
def challenge_csv():
    return send_file(ROOT / "challenge.csv", as_attachment=True, download_name="IncidentIQ_Synthetic_Challenge.csv")


def benchmark_cases():
    return json.loads((ROOT / "auditor_questions.json").read_text(encoding="utf-8"))


def benchmark_audit(case):
    with (ROOT / case["file"]).open(encoding="utf-8-sig", newline="") as stream:
        tickets = read_batch(stream, "", "")
    return new_audit(tickets, case["file"], use_model=False)


@app.route("/benchmark", methods=["GET", "POST"])
def browser_benchmark():
    cases = benchmark_cases()
    if request.method == "POST":
        body = request.get_json()
        if not isinstance(body, dict) or not isinstance(body.get("ranking"), dict):
            abort(400)
        case = next((item for item in cases if item["id"] == body.get("case")), None)
        if case is None:
            abort(404)
        return investigate(benchmark_audit(case), case["question"], use_model=False, browser_result=body["ranking"])
    for case in cases:
        case["baseline"] = investigate(benchmark_audit(case), case["question"], use_model=False, prepare_browser=True)
    return render_template("benchmark.html", cases=cases)


@app.post("/run")
def run():
    sample = request.form.get("source") == "sample"
    upload = request.files.get("file")
    try:
        if sample:
            content = sample_text()
        elif upload and upload.filename.lower().endswith(".csv"):
            content = upload.read().decode("utf-8-sig")
        else:
            raise ValueError("Choose a CSV file or run the synthetic sample.")
        if HOSTED and not sample and request.form.get("synthetic") != "yes":
            raise ValueError("Confirm that the CSV contains synthetic incident records.")
        if HOSTED and len(content.encode()) > 48 * 1024:
            raise ValueError("The hosted demo accepts CSVs up to 48 KB.")
        month = request.form.get("month", "").strip()
        if month:
            datetime.strptime(month, "%Y-%m")
        service = request.form.get("service", "").strip()[:100]
        tickets = read_batch(io.StringIO(content), month, service)
    except (ValueError, UnicodeError) as error:
        return render_template("index.html", error=str(error)), 400

    source = "Synthetic sample" if sample else Path(upload.filename).name[:160]
    serializer = signer() if HOSTED else None
    audit = new_audit(tickets, source, month, service, use_model=not HOSTED or bool(serializer))
    if HOSTED:
        state = {"token": serializer.dumps(audit)} if serializer else {
            "csv": content, "source": source, "month": month, "service": service,
        }
        return dashboard("sample", audit, state=state)
    return save_new_audit(audit)


@app.get("/audit/<audit_id>")
def view(audit_id):
    if HOSTED:
        if audit_id != "sample":
            abort(404)
        audit = hosted_audit()
        return dashboard(audit_id, audit, state={"csv": sample_text(), "source": audit["source"]})
    with closing(connect()) as db:
        audit = load(db, audit_id)
    return dashboard(audit_id, audit)


def dashboard(audit_id, audit, saved=None, state=None):
    counts = Counter(f.get("final", f["suggested"]) for f in audit["findings"])
    pending = sum(outstanding(f) for f in audit["findings"])
    ticket_pending = audit["count"] - len(audit["ticket_reviewed"]) if "coverage" in audit else 0
    return render_template("index.html", audit=audit, audit_id=audit_id, counts=counts,
                           pending=pending, ticket_pending=ticket_pending, saved=saved or {}, state=state or {}, quality=summarize(audit))


@app.post("/audit/<audit_id>/investigate")
def investigate_route(audit_id):
    question = request.form.get("question", "").strip()
    if not question or len(question) > 400:
        return {"message": "Enter a question of 1 to 400 characters."}, 400
    if HOSTED:
        if audit_id != "sample":
            abort(404)
        audit = restore_hosted_audit(parse_object("state"))
        apply_decisions(audit, parse_object("saved"))
    else:
        with closing(connect()) as db:
            audit = load(db, audit_id)
    engine = request.form.get("engine", "default")
    return investigate(audit, question, use_model=engine == "default",
                       prepare_browser=engine == "browser",
                       browser_result=parse_object("model_result") if engine == "browser-result" else None)


@app.post("/audit/<audit_id>/review")
def review(audit_id):
    if HOSTED:
        if audit_id != "sample":
            abort(404)
        state = parse_object("state")
        audit = restore_hosted_audit(state)
        saved = parse_object("saved")
        saved.update(form_decisions(audit))
        saved.update(form_ticket_reviews(audit))
        apply_decisions(audit, saved)
        apply_ticket_reviews(audit, saved)
        if request.form.get("export"):
            return workbook_response(audit)
        return dashboard(audit_id, audit, saved, state)
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        audit = load(db, audit_id)
        apply_decisions(audit, form_decisions(audit))
        apply_ticket_reviews(audit, form_ticket_reviews(audit))
        db.execute("UPDATE audit SET data = ? WHERE id = ?", (json.dumps(audit), audit_id))
    return redirect(url_for("view", audit_id=audit_id), 303)


def hosted_audit():
    return new_audit(read_batch(io.StringIO(sample_text()), "", ""), "Synthetic sample", use_model=False)


def restore_hosted_audit(state):
    if not state:
        return hosted_audit()
    if state.get("quality") is True:
        try:
            sample, exceptions = audit_budget(state)
            seed = uuid.UUID(hex=state["seed"]).hex
        except (ValueError, TypeError, KeyError, AttributeError):
            abort(400, "Invalid quality audit selection.")
        tickets = demo_population(read_batch(io.StringIO(sample_text()), "", ""))
        return planned_audit(tickets, "Synthetic 3,000-incident population", "", "", sample, exceptions, seed)
    if "token" in state:
        try:
            serializer = signer()
            if not serializer or not isinstance(state["token"], str):
                raise ValueError
            return serializer.loads(state["token"], max_age=8 * 3600)
        except (ValueError, BadData):
            abort(400, "The audit session expired. Run the batch again.")
    try:
        text, source = state["csv"], state["source"]
        month, service = state.get("month", ""), state.get("service", "")
        if not all(isinstance(value, str) for value in (text, source, month, service)):
            raise ValueError
        if len(text.encode()) > 48 * 1024:
            raise ValueError
        tickets = read_batch(io.StringIO(text), month, service)
        return new_audit(tickets, source[:160], month, service, use_model=False)
    except (ValueError, KeyError):
        abort(400, "Invalid incident batch state.")


def form_decisions(audit):
    decisions = {}
    for index in range(len(audit["findings"])):
        decision = request.form.get(f"decision-{index}", "")
        if decision:
            decisions[str(index)] = {
                "decision": decision,
                "note": request.form.get(f"note-{index}", "").strip()[:1000],
            }
    if "coverage" in audit:
        for index, finding in enumerate(audit["findings"]):
            if (request.form.get(f"confirm-flags-{index // 7}") == "yes" and
                str(index) not in decisions and outstanding(finding) and finding["suggested"] == "Fail"):
                decisions[str(index)] = {"decision": "Approve", "note": "Reviewer confirmed the flagged checks on this ticket."}
    return decisions


def form_ticket_reviews(audit):
    return {"ticket-" + str(index): True
            for index, _ in enumerate(audit.get("coverage", {}).get("tickets", {}))
            if request.form.get("ticket-" + str(index)) == "yes"}


def apply_ticket_reviews(audit, decisions):
    for index, ticket in enumerate(audit.get("coverage", {}).get("tickets", {})):
        if decisions.get("ticket-" + str(index)) is True:
            audit["ticket_reviewed"][ticket] = True


def parse_object(field):
    try:
        saved = json.loads(request.form.get(field, "{}"))
        if not isinstance(saved, dict):
            raise ValueError
        return saved
    except ValueError:
        abort(400, "Invalid review state.")


def apply_decisions(audit, decisions):
    for index, finding in enumerate(audit["findings"]):
        entry = decisions.get(str(index))
        if entry is None:
            continue
        if not isinstance(entry, dict):
            abort(400, "Invalid review decision.")
        decision, note = entry.get("decision"), entry.get("note")
        if not isinstance(decision, str) or decision not in DECISIONS or not isinstance(note, str):
            abort(400, "Invalid review decision.")
        note = note.strip()[:1000]
        if decision not in {"Approve", "Approve action"} and not note:
            abort(400, "Add a review note for each correction or rejection.")
        finding["final"] = {"Approve": finding["suggested"], "Reject": "Rejected", "Approve action": "Fail"}.get(decision, decision)
        finding.setdefault("reviews", []).append({
            "decision": decision, "note": note,
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds") if not HOSTED else None,
        })


@app.get("/audit/<audit_id>/report")
def report(audit_id):
    if HOSTED:
        abort(405)
    with closing(connect()) as db:
        audit = load(db, audit_id)
    return workbook_response(audit)


def workbook_response(audit):
    if any(outstanding(f) for f in audit["findings"]):
        abort(409, "Review all failed or uncertain findings before export.")
    if "coverage" in audit and len(audit["ticket_reviewed"]) != audit["count"]:
        abort(409, "Confirm all sampled and exception tickets before export.")
    workbook = Workbook()
    quality = summarize(audit)
    checks = workbook.active
    checks.title = "Audited Incidents"
    capa = workbook.create_sheet("CAPA Tracker")
    service = workbook.create_sheet("Service Review")
    sla = workbook.create_sheet("SLA Evidence")
    service.append(["Section", "Metric", "Value", "Supporting detail"])
    service.append(["Scope", "Batch", audit["source"],
                    f"Month: {audit.get('month') or 'All'} | Service: {audit.get('service') or 'All'}"])
    service.append(["Quality", "Confirmed non-conformities", quality["confirmed"], "Reviewer-approved or corrected to Fail"])
    service.append(["Backlog", "Ageing incidents", len(quality["ageing"]),
                    ", ".join(item["id"] for item in quality["ageing"])])
    for kind, counts in quality["sla"].items():
        for status in SLA_STATES:
            service.append(["SLA", f"{kind} {status}", counts[status], "Exported SLA records"])
        service.append(["SLA", f"{kind} breach rate", f"{counts['Breached']}/{counts['decided']}",
                        "Denominator includes Met and Breached only"])
    for queue in quality["queues"]:
        response, resolution = queue["response"], queue["resolution"]
        service.append(["Queue", queue["name"], len(queue["tickets"]),
                        f"{queue['backlog']} open · {queue['ageing']} ageing · "
                        f"response breaches {response['Breached']}/{response['decided']} · "
                        f"resolution breaches {resolution['Breached']}/{resolution['decided']}"])
    for check, ids in quality["confirmed_patterns"].items():
        service.append(["Pattern", check, len(ids), ", ".join(ids)])
    sla.append(["Incident", "Queue", "SLA", "Status", "Target hours", "Elapsed hours", "Paused hours", "Event evidence"])
    for incident in audit.get("incidents", []):
        for item in incident["sla"]:
            sla.append([incident["id"], incident["queue"], item["kind"], item["status"], item["target"],
                        item["elapsed"], item["pause"], item["note"]])
    checks.append(["Incident", "Check", "Agent result", "Audit outcome", "Evidence", "Criterion",
                   "Reason", "Review note", "Reviewed UTC", "Policy version", "Evaluation mode"])
    capa.append(["Incident", "Non-conformity", "Evidence", "Criterion", "Corrective action",
                 "Preventive action", "Status"])
    failures = Counter(f["check"] for f in audit["findings"] if f.get("final") == "Fail")
    for finding in audit["findings"]:
        last = finding.get("reviews", [{}])[-1]
        checks.append([finding["incident"], finding["check"], finding["suggested"], finding.get("final", finding["suggested"]),
                       finding["evidence"], finding["rule"], finding["reason"], last.get("note"),
                       last.get("at"), audit["version"], audit["model"]])
        if finding.get("final") == "Fail":
            preventive = ("Check the queue for overdue updates during daily review."
                          if finding["check"] == "Work notes" else
                          "Review the recurring finding with the service team and update its checklist.")
            capa.append([finding["incident"], finding["check"], finding["evidence"], finding["rule"],
                         finding["action"], preventive if failures[finding["check"]] >= 2 else "", "Approved" if last.get("decision") == "Approve action" else "Proposed"])
    worksheets = [(checks, [17, 20, 26, 26, 58, 43, 45, 36, 28, 17, 25]),
                  (capa, [17, 22, 58, 43, 45, 48, 15])]
    if "coverage" in audit:
        workbook.remove(service)
        workbook.remove(sla)
        coverage_sheet = workbook.create_sheet("Audit Coverage")
        coverage = audit["coverage"]
        coverage_sheet.append(["Area", "Item", "Count or result", "Detail"])
        for key in ("population", "flagged", "flagged_unselected", "sample", "exceptions", "seed"):
            coverage_sheet.append(["Selection", key.title(), coverage[key], ""])
        coverage_sheet.append(["Selection", "Human reviewed", len(audit["ticket_reviewed"]),
                               "Screening results do not represent human approval."])
        for queue, counts in coverage["strata"].items():
            coverage_sheet.append(["Queue", queue, counts["screened"], f"{counts['sampled']} independently sampled"])
        for check, counts in coverage["checks"].items():
            for outcome, count in counts.items():
                coverage_sheet.append(["Screening", check, count, outcome])
        for ticket, record in coverage["tickets"].items():
            coverage_sheet.append(["Worklist", ticket, record["lane"], record["queue"]])
        worksheets.append((coverage_sheet, [18, 25, 36, 66]))
    else:
        worksheets.extend([(service, [16, 30, 25, 76]), (sla, [17, 24, 16, 18, 18, 18, 18, 60])])
    for sheet, widths in worksheets:
        sheet.freeze_panes = "C2"
        sheet.auto_filter.ref = sheet.dimensions
        for col, width in enumerate(widths, 1):
            sheet.column_dimensions[get_column_letter(col)].width = width
        for row in sheet.iter_rows():
            for cell in row:
                if isinstance(cell.value, str):
                    cell.data_type = "s"
                cell.alignment = Alignment(vertical="top", wrap_text=True)
                cell.font = Font(name="Calibri", size=11, bold=cell.row == 1,
                                 color="FFFFFF" if cell.row == 1 else "173041")
                if cell.row == 1 or cell.row % 2 == 0:
                    cell.fill = PatternFill("solid", fgColor="163744" if cell.row == 1 else "EAF3F2")
            sheet.row_dimensions[row[0].row].height = 27 if row[0].row == 1 else 59
    output = io.BytesIO()
    workbook.save(output)
    output.seek(0)
    return send_file(output, as_attachment=True, download_name="IncidentIQ_Audit.xlsx")


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.getenv("INCIDENTIQ_PORT", "8067")))
