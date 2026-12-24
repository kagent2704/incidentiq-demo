# How IncidentIQ works

[User guide](user-guide.md) · [Live demo](https://incidentiq-demo-delta.vercel.app/)

The public demo simulates one scheduled cycle on demand. It uses Python rules and keyword matching with a fixed synthetic dataset. A recurring scheduler, live ServiceNow access and contextual model decisions belong to the proposed production design.

## Request and data flow

```mermaid
flowchart TD
    A["Home page"] --> B["GET /audit-cycle"]
    B --> C["Read sample.csv"]
    C --> D["Generate synthetic incidents and apply window"]
    D --> E["Evaluate seven checks per incident"]
    E --> F["Count outcomes and select examples"]
    F --> G["Render report"]
    G --> H["POST /audit-cycle with acknowledgement and optional note"]
    H --> I{"Review valid?"}
    I -- No --> J["Return report with error"]
    I -- Yes --> K["Build and download Excel workbook"]
```

[app.py](../app.py) handles the requests. Both requests rebuild the report from the same inputs. The browser submits the acknowledgement and note. The server calculates the outcomes and generates the workbook in memory. A missing acknowledgement or note over 500 characters returns HTTP 400. The export records the review time and note. The demo has no authenticated reviewer identity or durable sign-off ledger for this flow.

## What counts as an incident in this run?

[cycle_audit.py](../cycle_audit.py) calls [audit_plan.py](../audit_plan.py) to repeat the six sample records with unique IDs. It shifts dates in groups to create a reproducible set of 3,000 synthetic incidents. The fixed window starts on 1 November 2026 and ends before 1 December 2026 UTC.

- 114 records closed before the start and are excluded.
- 2,544 opened inside the window. Another 342 carried over from earlier dates.
- Each of the 2,886 included incidents gets seven result rows. The four intake checks are **Not applicable** for carryovers. Resolution is **Not applicable** for open incidents.

The generator places all openings before the cut-off. Production ingestion would need explicit date filtering and reconciliation against the source population.

## How the seven checks work

[audit.py](../audit.py) defines the demo policy and evaluator. The cycle calls it with model use disabled.

| Check | Current evaluation | Production evidence to confirm |
| --- | --- | --- |
| Logging | Match recognised issue terms to the description and check required attachment metadata. | Original report and evidence requirements |
| Priority | Compare impact with allowed priorities. Widespread impact permits P1 or P2. | Approved impact and urgency matrix |
| Category | Match issue terms to Network, Access or Application. Ambiguous matches need judgement. | Client taxonomy and examples |
| First assignment | Compare the supplied first team with the expected team for the inferred category. | Earliest qualifying assignment and routing policy |
| Status | A stopped clock needs a reason beyond generic labels such as “pending”. | Status transitions and contemporaneous justification |
| Work notes | Check the longest interval and whether each in-window note records an action and status. | Dated notes, eligible states and agreed time basis |
| Resolution | Check for a resolution code, fix and method on resolved or closed tickets. | Closure evidence and an agreed quality rubric |

The status check uses a supplied clock and reason. It cannot reconstruct a sequence of pauses. The resolution check tests field presence. A populated field alone cannot establish that the fix was effective.

## Example decision path for work notes

```mermaid
flowchart TD
    A["Read opening time, notes and closure or audit cut-off"] --> B{"History and timestamps usable?"}
    B -- No --> C["Insufficient evidence"]
    B -- Yes --> D["Use opening or last prior note as baseline"]
    D --> E["Measure intervals through closure or cut-off"]
    E --> F{"Gap over 72 hours or incomplete update?"}
    F -- Yes --> G["Fail"]
    F -- No --> H["Pass"]
```

The evaluator uses elapsed hours. A gap of exactly 72 hours passes the timing test. An explicitly empty list can still produce a measurable interval. A malformed history produces an evidence gap. The last prior note lets the audit identify a gap that crosses the start of the window.

## Report integrity and operational limits

The report counts every result and shows the first example for each check and non-pass outcome other than **Not applicable**. Examples are illustrative. The workbook preserves every rule, outcome, evidence string and reason. A reviewer can reconcile the seven summary rows against the evidence sheet.

For production, bind each review to an immutable run ID, dataset snapshot and policy version. Use an approved read-only feed, validate history coverage and schedule one run per 30-day window. Test retries for duplicate reports. Validate contextual checks against auditor-labelled cases before automating decisions. Measure reviewer effort and missed material findings separately.
