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
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from audit import REVIEW, VERSION, evaluate, read_batch

ROOT = Path(__file__).resolve().parent
app = Flask(__name__)
app.config.update(MAX_CONTENT_LENGTH=512 * 1024, DATABASE=ROOT / "incidentiq.db")
HOSTED = os.getenv("VERCEL") == "1"
DECISIONS = {"Approve", "Reject", "Pass", "Fail", REVIEW}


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
    return {"hosted": HOSTED}


def demo_tickets():
    with (ROOT / "sample.csv").open(encoding="utf-8-sig", newline="") as sample:
        return read_batch(sample, "", "")


@app.get("/")
def home():
    return render_template("index.html")


@app.post("/run")
def run():
    sample = request.form.get("source") == "sample"
    if HOSTED:
        if not sample:
            abort(400, "The hosted demo uses the bundled synthetic batch.")
        return redirect(url_for("view", audit_id="sample"), 303)
    upload = request.files.get("file")
    try:
        if sample:
            content = (ROOT / "sample.csv").read_text(encoding="utf-8-sig")
        elif upload and upload.filename.lower().endswith(".csv"):
            content = upload.read().decode("utf-8-sig")
        else:
            raise ValueError("Choose a CSV file or run the synthetic sample.")
        month = request.form.get("month", "").strip()
        if month:
            datetime.strptime(month, "%Y-%m")
        tickets = read_batch(io.StringIO(content), month, request.form.get("service", "").strip())
    except (ValueError, UnicodeError) as error:
        return render_template("index.html", error=str(error)), 400

    findings = [finding for ticket in tickets for finding in evaluate(ticket)]
    audit_id = uuid.uuid4().hex
    audit = {"findings": findings, "count": len(tickets), "version": VERSION,
             "source": "Synthetic sample" if sample else Path(upload.filename).name,
             "model": os.getenv("INCIDENTIQ_OLLAMA_MODEL") or "Offline rules",
             "created": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    with closing(connect()) as db, db:
        db.execute("INSERT INTO audit VALUES (?, ?)", (audit_id, json.dumps(audit)))
    return redirect(url_for("view", audit_id=audit_id), 303)


@app.get("/audit/<audit_id>")
def view(audit_id):
    if HOSTED:
        if audit_id != "sample":
            abort(404)
        return dashboard(audit_id, hosted_audit())
    with closing(connect()) as db:
        audit = load(db, audit_id)
    return dashboard(audit_id, audit)


def dashboard(audit_id, audit, saved=None):
    counts = Counter(f.get("final", f["suggested"]) for f in audit["findings"])
    repeat = Counter(f["check"] for f in audit["findings"] if f.get("final", f["suggested"]) == "Fail")
    pending = sum(f["suggested"] != "Pass" and "final" not in f for f in audit["findings"])
    return render_template("index.html", audit=audit, audit_id=audit_id, counts=counts,
                           pending=pending, saved=saved or {}, repeat={k: v for k, v in repeat.items() if v >= 2})


@app.post("/audit/<audit_id>/review")
def review(audit_id):
    if HOSTED:
        if audit_id != "sample":
            abort(404)
        audit = hosted_audit()
        saved = saved_decisions()
        saved.update(form_decisions(audit))
        apply_decisions(audit, saved)
        if request.form.get("export"):
            return workbook_response(audit)
        return dashboard(audit_id, audit, saved)
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        audit = load(db, audit_id)
        apply_decisions(audit, form_decisions(audit))
        db.execute("UPDATE audit SET data = ? WHERE id = ?", (json.dumps(audit), audit_id))
    return redirect(url_for("view", audit_id=audit_id), 303)


def hosted_audit():
    tickets = demo_tickets()
    return {"count": len(tickets), "source": "Synthetic sample", "version": VERSION,
            "model": "Offline rules", "findings": [
                finding for ticket in tickets for finding in evaluate(ticket, use_model=False)
            ]}


def form_decisions(audit):
    decisions = {}
    for index in range(len(audit["findings"])):
        decision = request.form.get(f"decision-{index}", "")
        if decision:
            decisions[str(index)] = {
                "decision": decision,
                "note": request.form.get(f"note-{index}", "").strip()[:1000],
            }
    return decisions


def saved_decisions():
    try:
        saved = json.loads(request.form.get("saved", "{}"))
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
        if decision != "Approve" and not note:
            abort(400, "Add a review note for each correction or rejection.")
        finding["final"] = {"Approve": finding["suggested"], "Reject": "Rejected"}.get(decision, decision)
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
    if any(f["suggested"] != "Pass" and "final" not in f for f in audit["findings"]):
        abort(409, "Review all failed or uncertain findings before export.")
    workbook = Workbook()
    checks = workbook.active
    checks.title = "Audited Incidents"
    capa = workbook.create_sheet("CAPA Tracker")
    checks.append(["Incident", "Check", "Agent result", "Audit outcome", "Evidence", "Criterion",
                   "Reason", "Review note", "Reviewed UTC", "Policy version", "Evaluation mode"])
    capa.append(["Incident", "Non-conformity", "Evidence", "Criterion", "Corrective action",
                 "Preventive action", "Status"])
    failures = Counter(f["check"] for f in audit["findings"] if f.get("final") == "Fail")
    for finding in audit["findings"]:
        last = finding.get("reviews", [{}])[-1]
        checks.append([finding["incident"], finding["check"], finding["suggested"], finding.get("final", "Pass"),
                       finding["evidence"], finding["rule"], finding["reason"], last.get("note"),
                       last.get("at"), audit["version"], audit["model"]])
        if finding.get("final") == "Fail":
            preventive = ("Check the queue for overdue updates during daily review."
                          if finding["check"] == "Work notes" else
                          "Review the recurring finding with the service team and update its checklist.")
            capa.append([finding["incident"], finding["check"], finding["evidence"], finding["rule"],
                         finding["action"], preventive if failures[finding["check"]] >= 2 else "", "Proposed"])
    for sheet, widths in [(checks, [17, 20, 26, 26, 58, 43, 45, 36, 28, 17, 25]),
                          (capa, [17, 22, 58, 43, 45, 48, 15])]:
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
