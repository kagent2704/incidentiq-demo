# IncidentIQ

IncidentIQ is a local, pro-code incident quality audit demo. One Python workflow reads incident records, evaluates seven checks, records reviewer decisions, and exports an Excel workbook.

## Run locally

From this folder, with Python 3.10 or later:

```powershell
python -m pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:8067 and choose **Run synthetic sample**. Review the failed and uncertain checks, save decisions, then download the workbook. To correct a finding, choose a replacement result and add a reason. A rejected finding is retained in the audit sheet and excluded from the CAPA tracker.

The sample contains a clean resolved ticket, repeated work-note gaps, a missing assignment history, and examples spanning all seven checks. The longest update interval is measured from opening through resolution or the audit cut-off. The demo interprets three days as 72 elapsed hours and applies a small demo impact and routing matrix.

## CSV input

Use sample.csv as the template. The month filter uses the opening timestamp and the service filter is an exact case-insensitive match. Timestamps use YYYY-MM-DDTHH:MM in a common local timezone. Notes use timestamp~action~current status, with | between entries. Use one line per incident. Sample audit cut-offs are fixed in the source data. Use synthetic or authorized anonymized records.

## Optional local model

The default uses deterministic rules and keyword heuristics. If you already run Ollama on port 11434 and have a model installed, set its local model name before starting the app:

```powershell
$env:INCIDENTIQ_OLLAMA_MODEL = "your-installed-model"
python app.py
```

The local model can reassess baseline passes for logging, category and resolution. Missing evidence and rule failures retain their baseline result. A failed or invalid model response sends that check to human review. Clear this environment variable to return to offline mode.

Reviews and their history are stored in incidentiq.db next to the app. Failed and uncertain findings require a reviewer decision before export. Open incidents show resolution as deferred for review. This local demo uses CSV input, a single reviewer, and local workbook download. Findings and action suggestions do not change incident tickets.


## Vercel deployment

Import this repository into Vercel with the Flask framework preset. The entrypoint is app.py. The hosted demo runs the bundled synthetic batch with offline rules. It carries reviewer decisions in the current page's form between submissions and regenerates the audit against the same source on each request. Starting a new audit or refreshing the original results URL clears that state. The hosted workspace has no incident upload or shared audit history. Run locally to upload CSVs, persist reviews in SQLite, or connect to Ollama.
