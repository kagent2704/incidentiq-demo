# IncidentIQ user guide

[Open the live demo](https://incidentiq-demo-delta.vercel.app/) · [How the agent works](agent-design.md)

Use the demo to review one 30-day audit of built-in sample incidents. The run starts when you select the button. The public workflow has a fixed dataset and audit window.

```mermaid
flowchart LR
    A["Run 30-day demo audit"] --> B["Read the seven rows"]
    B --> C["Expand a finding"]
    C --> D["Add an optional note"]
    D --> E["Tick report approval"]
    E --> F["Download Excel"]
```

## 1. Run the audit

Select **Run 30-day demo audit**. The report covers 1–30 November 2026 UTC. The displayed end date, 1 December, is excluded. Expect **2,886 incidents**, including 342 opened before November that remained in scope.

## 2. Read the report

Under **1. See what the audit found**, each row represents one check. Read across the row to see how many incidents received each outcome.

| Outcome | What it means | What to do |
| --- | --- | --- |
| Pass | The available evidence meets the demo rule. | Use the evidence tab for a spot check. |
| Fail | The rule detected a problem. | Inspect an example and record any follow-up. |
| Insufficient evidence | The input could not support a decision. | Identify the missing or unusable source data. |
| Needs judgement | The automated check could not settle the interpretation. | Ask the relevant service owner to clarify the case. |
| Not applicable | The check falls outside the incident’s scope for this cycle. | Exclude it when calculating a rate for applicable cases. |

**Try the work notes row.** It shows 942 passes, 1,482 failures and 462 cases with insufficient evidence. These sum to 2,886. A single incident can fail several checks, so adding failures across rows counts failed checks.

## 3. Inspect an example

Under **2. Review the report**, expand a finding. Read the **Rule**, compare it with the **Evidence**, then read the reason below it. The page shows one example per check and outcome for failures and unresolved results.

- **SYN-00002** has no recorded entries over 144 hours from opening to closure. The 72-hour rule fails. The interval starts before November because this ticket carried over.
- **SYN-00017** has unavailable history. The agent records insufficient evidence because it cannot establish the update interval.

## 4. Approve once and export

Under **3. Approve and download**, enter an optional note of up to 500 characters. For example, “Check why work-note history is unavailable for 462 incidents.”

Tick **I reviewed the audit report and approve it for export** and select **Approve and download workbook**. This authorises the export. Every ticket result retains its automated outcome. If the download is blocked, check the acknowledgement and note length.

## 5. Use the workbook

Open **IncidentIQ_Audit_2026-11-01.xlsx** in Excel.

- **Audit report** contains the window, policy version, counts, review timestamp and note.
- **Check evidence** contains 20,202 results. Filter **Check** to **Work notes** and **Outcome** to **Fail** to see the 1,482 matching records. Filter **Incident** to a single ID to see all seven results for that ticket.

Save the file before leaving the page. The downloadable workbook is the record of this review.
