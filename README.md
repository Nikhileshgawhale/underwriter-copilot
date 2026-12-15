# AI-Assisted Insurance Policy Wording Review

[![CI](https://github.com/Nikhileshgawhale/underwriter-copilot/actions/workflows/ci.yml/badge.svg)](https://github.com/Nikhileshgawhale/underwriter-copilot/actions/workflows/ci.yml)

**▶ Live demo:** <!-- LIVE_DEMO_URL --> _(review console with a pre-computed sample submission; no login needed)_

An AI-assisted system that helps an underwriter review broker-submitted policy
wording: it reads the documents (including scanned PDFs, via OCR), parses them, compares each clause against the insurer's
**standard wording**, detects **red-line breaches** from narrative policy rules,
retrieves and ranks **relevant prior approvals**, and presents every finding with
**exact-text evidence, source, and a confidence score** — with an Angular review
console where the underwriter confirms or overrides each finding.

Built as an event-driven microservice pipeline on a production-style Azure stack,
with a fully local Docker equivalent so it runs end-to-end on one machine.

> **Design principle:** decision-support, not automation. Every finding is grounded
> in an exact text span, precedent citations are filtered to avoid unsupported
> matches, all prompts/outputs are audited, and the underwriter always has the final say.

## Try the live demo (2 minutes)

1. Open the live demo link above. The left pane lists 7 findings for a synthetic Technology PI submission, red lines first.
2. Click a finding: the centre shows the broker's wording next to the insurer's standard wording with the exact evidence highlighted.
3. Look at the **Prior Approvals** pane: one precedent is relevant but narrower, the other is a different line of business and is flagged **not relevant**. This is the guard against citing the wrong precedent.
4. Accept, reject or modify a few findings, add a note, then make a submission decision (accepting with red lines open triggers a warning).
5. Click **Export audit log** to download every decision with timestamps.
6. Click **Review your documents**, then **Replay a sample review**. It plays back a recorded run
   where the broker wording was uploaded as a scanned, image-only PDF: OCR, comparison, red lines,
   precedents. The **Read from** strip then shows which file came through OCR, and with what confidence.

> The demo serves the `findings.json` that the pipeline produced; it does not call
> Azure OpenAI live, so it costs nothing and can't go down with an API key. The hosted demo
> can't process your own files; for that, run the app locally (below). Decisions are
> stored in your browser only (localStorage). Run the pipeline yourself (below) to
> regenerate the findings.

## Underwriter review console

![Underwriter Copilot review console](docs/ui-preview.svg)

Three-pane workflow: findings ranked by severity (left), the selected finding with broker
vs standard wording and the exact evidence highlighted (centre), and ranked prior approvals
with transferability warnings (right). The underwriter accepts, rejects, or modifies each
finding, and every action is written to the audit trail.

## Architecture

```mermaid
flowchart LR
    subgraph Ingest
      B[Broker submission<br/>DOCX / PDF / scans / XLSX]
    end
    B --> BLOB[(Azure Blob<br/>source files)]
    BLOB --> O[Text extraction<br/>PDF text layer · Tesseract OCR]
    O --> P[Parse · Segment · Normalise]
    P --> MDB[(MongoDB<br/>parsed clauses)]
    P --> C[Clause Comparison<br/>Azure OpenAI]
    C --> R[Red-Line Detection<br/>Azure OpenAI]
    R --> PR[Precedent Retrieval<br/>Azure AI Search + LLM rerank]
    AIS[(Azure AI Search<br/>vector + hybrid)] <--> PR
    PR --> F[Findings Assembly<br/>evidence · source · confidence]
    F --> MDB
    F --> UI[Angular Underwriter Console]
    UI --> D[(Azure SQL<br/>decisions + audit trail)]
    UI -->|Accept / Reject / Modify| FB[Feedback loop]

    K{{Apache Kafka · event per stage}}
    P -.-> K
    C -.-> K
    R -.-> K
    PR -.-> K
    F -.-> K
```

**Processing flow:** `ingest → extract text (OCR for scans) → parse → segment → normalise → clause comparison → red-line
detection → precedent retrieval → findings assembly → underwriter review → decision/feedback`.
Each stage emits a Kafka event and persists to the relevant store; on AKS every stage can
scale independently.

| Capability | Technology | Implementation |
|---|---|---|
| OCR | Tesseract | `pytesseract` + PyMuPDF — scanned PDF pages and images, with per-document confidence |
| Web app | FastAPI | `src/api.py` — upload, background review jobs, serves the console |
| File storage | Azure Blob Storage | `azure-storage-blob` → Azurite locally / Azure in prod |
| Event streaming | Apache Kafka | `kafka-python` → real Kafka broker (Docker) |
| LLM + embeddings | Azure OpenAI | clause / red-line / relevance reasoning + `text-embedding-3` |
| Vector + hybrid search | Azure AI Search | `azure-search-documents` — precedent retrieval |
| Document store | MongoDB | `pymongo` — parsed clauses + findings reports |
| Relational + audit | Azure SQL Server | `pymssql` — immutable audit trail of prompts/outputs |
| Frontend | Angular | `angular-ui/` underwriter review console |
| Orchestration | Azure Kubernetes Service | `k8s/` deployment manifests (target-state) |
| Backend | Python | event-driven services in `src/` |

Every component uses the **same SDK/API surface** as the managed Azure service, so the
local Docker stack and a cloud deployment run identical code — only the endpoints change.

## Run it on your own documents

One command gives you the full app at **http://localhost:8000**: upload a submission,
watch the review run, then work through the findings in the console. Scanned PDFs and
photos of documents are read with **OCR** (Tesseract, included in the image). Your files
stay on your machine. Only the extracted clause text goes to the model you configure.

**Needs:** [Docker](https://docs.docker.com/get-docker/), plus either an OpenAI API key or a
free local model through [Ollama](https://ollama.com).

```bash
git clone https://github.com/Nikhileshgawhale/underwriter-copilot.git
cd underwriter-copilot
cp .env.example .env          # put your OPENAI_API_KEY in .env (or the Ollama lines)
docker compose up --build     # then open http://localhost:8000
```

Click **Review your documents** and upload:

| Input | Required | Formats |
|---|---|---|
| Broker wording (base wording first, then endorsements) | yes | DOCX, PDF, scanned PDF, PNG/JPG/TIFF, TXT |
| Your standard wording | yes | same |
| Red lines | yes | XLSX/CSV (`RedLineID, Category, Narrative Statement, Region, Line of Business`) or any document with one `RL-01: …` per line |
| Prior approvals | optional | DOCX, PDF, scan (`Reference: …`, `Line of Business: …` lines are picked up) |
| Schedule | optional | DOCX table or `Key: Value` lines (Insured, Broker Reference, Period of Insurance) |

Numbered clauses (`3. DEFENCE COSTS` followed by the clause text) are split automatically.
Each source file is shown with how it was read (DOCX, PDF text, or OCR with Tesseract's
confidence), and any finding whose quote can't be found word for word in the source is
flagged, with its confidence capped at 50%.

Want to try it without your own files? Upload the synthetic set in [`samples/`](samples/).

### Without Docker

```bash
pip install -r requirements.txt          # plus Tesseract for scans: https://tesseract-ocr.github.io/tessdoc/Installation.html
cp .env.example .env                     # add OPENAI_API_KEY

# Command line: review the sample, or your own files
python -m src.main -o report.json
python -m src.main --broker wording.pdf endorsement.pdf --standard standard.docx \
                   --red-lines red_lines.xlsx --priors prior.pdf -o report.json

# Web app
cd angular-ui && npm ci && npm run build && cd ..
uvicorn src.api:app --port 8000          # http://localhost:8000
```

For UI development, run `uvicorn src.api:app --reload` and `cd angular-ui && npm start`
(http://localhost:4200, with `/api` proxied to port 8000).

### API

| Endpoint | |
|---|---|
| `GET /api/health` | LLM configured? Tesseract available? Supported file types |
| `POST /api/reviews` | multipart: `broker[]`, `standard[]`, `red_lines`, `priors[]`, `schedule` → `{job_id}` |
| `GET /api/reviews/{job_id}` | status, current stage, progress, and the findings report when done |
| `POST /api/ocr` | one file → extracted text and how it was read (useful for checking a scan) |

Interactive docs at http://localhost:8000/docs.

## Full event-driven stack (Azure)

The same review also runs as the production-style pipeline: each stage publishes a Kafka
event, sources go to Blob, parsed clauses and findings to MongoDB, an audit trail to Azure
SQL, and precedents are retrieved through Azure AI Search.

```bash
pip install -r requirements-stack.txt
docker compose --profile stack up -d     # Kafka, MongoDB, SQL Server, Azurite
# .env: Azure OpenAI (chat + embeddings) and Azure AI Search keys
python -m src.pipeline --output findings.json
```

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

The suite replaces the model with a deterministic fake. That covers OCR on generated scans,
parsing every input format, the evidence check (a made-up quote must be flagged and capped),
the full review, and the upload API, all without a key or network. CI runs it on every push,
along with the UI build and the Docker build.

## Project layout

| Path | Description |
|---|---|
| `src/api.py` | Local web app: upload API + serves the review console |
| `src/main.py` | Command-line review of the sample or your own files |
| `src/review.py` | The review itself, shared by the app, CLI and pipeline |
| `src/pipeline.py` | Full-stack event-driven orchestrator (Kafka, Blob, Mongo, SQL, AI Search) |
| `src/ocr.py` | Text extraction: DOCX, PDF text layer, Tesseract OCR for scans and images |
| `src/document_parser.py` | Clause segmentation, schedules, red lines, prior approvals (any format) |
| `src/clause_comparator.py` | Broker vs standard wording comparison |
| `src/red_line_detector.py` | Red-line breach detection from narrative rules |
| `src/precedent_retriever.py` | Prior-approval retrieval + relevance ranking |
| `src/findings_generator.py` | Findings assembly and reporting |
| `src/llm_client.py` | Azure OpenAI / OpenAI wrapper |
| `src/infra/` | Blob, Kafka, MongoDB, Azure SQL, Azure AI Search clients |
| `Dockerfile` | One image: Angular console + FastAPI + Tesseract |
| `docker-compose.yml` | The app; `--profile stack` adds Kafka + MongoDB + SQL Server + Azurite |
| `tests/` | pytest suite (fake LLM, OCR, parsing, evidence check, API) |
| `k8s/` | AKS target-state deployment manifests |
| `angular-ui/` | Angular underwriter review console |

## How findings work

Each finding carries: `issue_type`, verbatim `evidence_broker` / `evidence_standard`
quotes (checked word for word against the source clause; a quote that can't be found is
flagged `evidence_verified: false` and its confidence is capped at 0.5), triggered red-line IDs, a precedent verdict, a recommended action, and a
0–1 confidence score. See `findings.json` for a full sample output.

### Sample input

`samples/` holds a **synthetic** submission (all names and wording are fictional and written
for this repo): a schedule, broker base wording, two endorsements, the insurer's standard
wording, a red-line spreadsheet and two prior approvals. The pipeline uses it by default.
Regenerate it with `python samples/build_samples.py`, or set `DOCS_DIR` to a folder with
your own documents using the same filenames.

## Design decisions

- **Decision support, not automation.** The system never accepts or declines a submission.
  It ranks findings, explains them and records the underwriter's call, because liability for
  the decision stays with a person.
- **Evidence must be verbatim.** Every finding quotes the broker and standard wording. Quotes
  are substring-checked against the parsed source; if the model paraphrases or invents text,
  the finding's confidence is capped so it can't look more certain than it is.
- **Precedents are filtered before they are cited.** Vector similarity alone happily matches
  a D&O defence-costs approval to a Tech PI defence-costs clause. Retrieval is followed by an
  LLM relevance check on line of business, scope (narrower / broader) and transferability
  notes, and irrelevant matches are shown as *not relevant* rather than hidden.
- **Red lines are written as prose, not rules.** Underwriting guidelines are narrative, so
  red-line detection reads them as text instead of forcing them into regexes that break
  when the wording changes.
- **OCR confidence carries through.** Scanned pages are OCR'd locally with Tesseract and the
  console shows which files came from OCR and how confident it was. OCR misreads surface the
  same way as model paraphrases: the quote won't match the source, so the finding is flagged.
- **Usable without the cloud.** The analysis lives in one function (`src/review.py`). The local
  app, the CLI and the Kafka pipeline all call it, so anyone can run a real review with one
  `docker compose up` and a key, or with a free local model.
- **Same code locally and in Azure.** Each infrastructure client uses the managed service's
  SDK, so the Docker stack (Azurite, Kafka, Mongo, SQL Server) and Azure differ only in
  endpoints.
- **Everything is auditable.** Prompts, model outputs and underwriter overrides are written
  to an append-only audit table; overrides double as labelled feedback for evaluation.

## Deploying the demo

The repo includes `vercel.json`: import it at [vercel.com/new](https://vercel.com/new), keep
the detected settings and deploy. Vercel builds `angular-ui/` and serves it as a static site.

## License

MIT
