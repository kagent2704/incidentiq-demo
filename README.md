# IncidentIQ

IncidentIQ is a Python/Flask demo for monthly service-quality audits. It evaluates the seven ticket-quality parameters, reads exported response and resolution SLA records, summarizes queue performance, and generates a reviewer-approved workbook.

## Run locally

```powershell
python -m pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:8067 and run the synthetic sample. To demonstrate a fresh audit, download and upload the second synthetic batch, select December 2026, and enter Retail Operations as the service line.

1. Compare the response and resolution SLA summaries. Expand a queue to inspect the status, target, measured elapsed time, pauses, and source event evidence for its tickets.
2. In the first batch, INC-1002 has a resolution breach, INC-1004 met its target after an approved pause, INC-1005 has unknown SLA results, and INC-1006 is open and ageing with its resolution SLA at risk.
3. Check recurring work-note findings. Approve, reject, or correct failed and uncertain findings, then save the decisions. Corrections and rejections require a reason. To approve a corrective action as well, use **Confirm failure and approve action** on a failed finding.
4. Export the **Audited Incidents**, **CAPA Tracker**, **Service Review**, and **SLA Evidence** worksheets. Confirmed failures enter CAPA, and confirmed repeats receive a suggested preventive action.

## Input and demo policies

Use sample.csv and challenge.csv as templates. Month filters on opening date and service line is an exact case-insensitive match. Use YYYY-MM-DDTHH:MM timestamps in a common local timezone. Work notes use timestamp~action~current status, with | between entries. Use one row per incident. The first assignment and current assignment group are separate fields.

SLA columns are flattened from synthetic exported SLA records. The response and resolution columns each carry exported status, target hours, chargeable elapsed hours, paused hours and event evidence. The demo uses exported status and elapsed time. Empty or invalid records are Unknown. It does not reconstruct SLA calendars. Breach-rate denominators include Met and Breached only. Ageing means a ticket is open for at least 120 elapsed hours at the audit cut-off. The work-note check separately uses a 72-hour interval, a demo interpretation of the three-day rule. Priority and routing use demo mappings.

## Contextual model configuration

The demo runs offline with deterministic rules and keyword heuristics by default. To enable model-assisted evaluation of description relevance, category, and resolution, configure these environment variables:

- INCIDENTIQ_MODEL_URL — a trusted OpenAI-compatible chat completions endpoint.
- INCIDENTIQ_MODEL — the model identifier accepted by that endpoint.
- INCIDENTIQ_MODEL_KEY — bearer token if required by your provider. For the exact Vercel AI Gateway endpoint, the app also accepts AI_GATEWAY_API_KEY or Vercel's runtime OIDC token.
- INCIDENTIQ_STATE_SECRET — a high-entropy signing secret required for hosted model mode. Signed audit state expires after eight hours.

The model processes contextual checks in one batch. It must return a source field and a verbatim quote that can be found in the provided ticket evidence. Invalid or unavailable assessments are marked Needs Human Review. Explicit missing-field failures and timestamp rules stay deterministic. The existing local Ollama option remains available via INCIDENTIQ_OLLAMA_MODEL when no chat endpoint is configured.

## Vercel

Import the repository using the Flask preset and root app.py entrypoint. The hosted workspace accepts only synthetic CSVs up to 48 KB and 30 matching incidents per audit. Hosted reviews and batch state travel with the current results page, so export before starting another audit or closing that page. Hosted mode uses offline evaluation until the model endpoint and signing secret are configured. Local mode persists audit and reviewer history in SQLite next to the app.

## Additional synthetic batches

| CSV | Month | Service line | Scenario |
| --- | --- | --- | --- |
| [Healthy baseline](synthetic_healthy_baseline.csv) | 2026-09 | Digital Services | Six resolved incidents with clean ticket checks and both SLAs met. |
| [SLA breaches and pauses](synthetic_sla_breaches_and_pauses.csv) | 2026-10 | Retail Operations | Actual breaches and incidents that met SLA after approved wait time. |
| [Ageing and repeat issues](synthetic_ageing_and_repeat_issues.csv) | 2026-11 | Workplace Support | Open queue backlog, an at-risk resolution SLA, and recurring work-note gaps. |
| [Missing and conflicting evidence](synthetic_missing_and_conflicting_evidence.csv) | 2026-12 | Corporate IT | Missing history, a clock export contradiction, and findings that require review. |

## Investigate an audit

Run a batch and open **Investigate this audit**. Try “What needs attention in Network Ops?”, “Which Network Ops resolution SLAs breached?”, or “Show repeated work-note issues.” The workspace derives findings and SLA numbers from the current batch and applies any saved reviewer decisions. Each result links to its ticket. With a model endpoint configured, the model prioritizes evidence IDs, and the application renders the corresponding verified facts. If the model is unavailable or returns invalid IDs, a small TF-IDF model matches the question to labeled audit intents and ranks evidence using those intents and verified severity.

### Run the contextual model locally

The optional Python model runner uses a Qwen2.5 Instruct GGUF file. Install its dependencies in a fresh Python virtual environment, then run these in two PowerShell windows from the repo:

```powershell
python -m pip install torch transformers gguf
python local_model.py "C:/path/to/qwen2.5-0.5b-instruct-q4_k_m.gguf"
```

```powershell
$env:INCIDENTIQ_MODEL_URL = "http://127.0.0.1:8068/v1/chat/completions"
$env:INCIDENTIQ_MODEL = "incidentiq-qwen"
python app.py
```

The model runner listens only on localhost. Vercel uses the same investigation integration with a separately configured OpenAI-compatible endpoint. The hosted investigation can rank evidence with the built-in TF-IDF model without an external endpoint.

## Auditor-question benchmark

[The benchmark cases](auditor_questions.json) cover six synthetic CSVs. Each positive case specifies the ticket ID, finding or SLA status, and the evidence that must appear beside it. The clean and unknown queue cases check that the agent returns no cards. These are demo regression cases, not a production accuracy estimate.

Back-to-back comparison uses identical rule-generated audits and only changes the investigation ranking step:

```powershell
python benchmark_investigation.py --mode ranker
python benchmark_investigation.py --mode both
```

Set the model endpoint and credentials before running both modes. The runner reports completed cases, citation recall in the first six cards, first relevant card, latency, and how often the model actually ran. A fallback does not count as an LLM-backed answer.

### Vercel AI Gateway configuration

Start with a Preview deployment. Set INCIDENTIQ_MODEL_URL to https://ai-gateway.vercel.sh/v1/chat/completions and INCIDENTIQ_MODEL to an approved Gateway model ID that supports JSON output. Use Vercel runtime OIDC or a Gateway API key stored as a sensitive environment variable. Set INCIDENTIQ_STATE_SECRET to a separately generated random signing secret if you also want model-assisted ticket checks. Redeploy after saving the variables. Keep the benchmark on synthetic data.

### Browser model without Gateway

In the investigation panel, choose **Qwen2.5 local model**. The first browser run downloads the approximately 469 MB Qwen2.5-0.5B-Instruct Q4_K_M model and the pinned wllama runtime. Inference runs in the browser. IncidentIQ validates the selected evidence IDs before rendering ticket citations and falls back to the current ranker if the browser engine or its output is unavailable. This mode ranks investigation evidence; the underlying seven ticket checks retain their existing configuration.

To reproduce the comparison with the same model weights, run a local llama.cpp server with the Qwen GGUF and use its loopback chat completions endpoint with `python benchmark_investigation.py --mode both`. The benchmark uses the same structured evidence contract and excludes model download time.

## Quality audits at volume

The home page opens the quality audit workspace. In the protected hosted workspace, run the 3,000-record synthetic population. Locally, import a normalised incident CSV up to 10 MB with up to 10,000 matching tickets. The sample CSV describes the expected shape. An authorised production ServiceNow connector and client field mapping are deployment work.

Set a review budget of up to 20 independently sampled tickets and up to 20 targeted exceptions. The screening stage runs the seven checks across the input population. A seed determines the order within assignment groups. The independent sample is drawn before ranking the remaining exceptions and the two worklists do not overlap. For each flag, the reviewer can inspect the rule and evidence, confirm proposed failures for one ticket together, and decide uncertain findings individually.

The workbook contains Audited Incidents, CAPA Tracker and Audit Coverage. Coverage records the seed, source scope, counts per check and assignment group, tickets selected in each lane and flagged tickets outside the review set. Screening counts are provisional. The bounded worklist does not estimate population compliance.

If a contextual model is configured in the local workspace, the upload form offers an opt-in model pass on the selected tickets. Screening and sampling run before any contextual model request. The previous service review workspace remains available separately.
