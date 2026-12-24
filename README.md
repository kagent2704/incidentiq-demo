# IncidentIQ

IncidentIQ is a Flask demo that simulates a **30-day incident quality audit**. It checks built-in sample incidents against seven rules and produces one report for the auditor to review before exporting to Excel.

[Live demo](https://incidentiq-demo-delta.vercel.app/) · [User guide](docs/user-guide.md) · [How the agent works](docs/agent-design.md)

## Run the audit

1. Select **Run 30-day demo audit**. The fixed window covers 1–30 November 2026 UTC. The report includes 2,886 synthetic incidents, including 342 carried over from earlier dates.
2. Review the counts for **Logging**, **Priority**, **Category**, **First assignment**, **Status**, **Work notes** and **Resolution**. Expand an example to inspect the rule, evidence and reason.
3. Add an optional follow-up note, tick **I reviewed the audit report and approve it for export**, then select **Approve and download workbook**.

The single acknowledgement authorises the export. Individual results retain their automated outcomes.

## Read the results

Each check reports **Pass**, **Fail**, **Insufficient evidence**, **Needs judgement** or **Not applicable**. For example, a documented gap longer than 72 hours fails the demo work-note rule. Unavailable note history produces an evidence gap.

The Excel file contains two worksheets.

| Worksheet | Contents |
| --- | --- |
| **Audit report** | Audit window, checklist version, counts by check, review timestamp and optional note |
| **Check evidence** | 20,202 results across seven checks per incident, with the rule, evidence and reason for each |

## Run locally

From the repository root, run these commands in a Python environment.

```powershell
python -m pip install -r requirements.txt
python app.py
```

Open [localhost on port 8067](http://127.0.0.1:8067/). Set the environment variable INCIDENTIQ_PORT before starting the app to use a different port.

## Implementation and scope

The current workflow starts on demand and uses rules and keyword matching. It reads [sample.csv](sample.csv) and rebuilds the report on export. The workbook records the review acknowledgement. The public workflow uses the built-in dataset exclusively.

- [app.py](app.py) serves the report, validates the acknowledgement and generates the workbook.
- [cycle_audit.py](cycle_audit.py) applies the audit window, counts outcomes and selects examples.
- [audit.py](audit.py) defines the seven rules and evaluates the evidence.

Production plans include recurring scheduling, an approved ServiceNow feed, authenticated review records and validated model-assisted checks. See the [agent design](docs/agent-design.md) for the decision diagrams and current limitations.
