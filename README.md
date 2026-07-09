# AI-Assisted Insurance Policy Wording Review

An AI-assisted system that helps an underwriter review broker-submitted policy
wording: it parses the documents, compares each clause against the insurer's
**standard wording**, detects **red-line breaches** from narrative policy rules,
retrieves and ranks **relevant prior approvals**, and presents every finding with
**exact-text evidence, source, and a confidence score** — with an Angular review
console where the underwriter confirms or overrides each finding.

Built as an event-driven microservice pipeline on a production-style Azure stack,
with a fully local Docker equivalent so it runs end-to-end on one machine.

> **Design principle:** decision-support, not automation. Every finding is grounded
> in an exact text span, precedent citations are filtered to avoid unsupported
> matches, all prompts/outputs are audited, and the underwriter always has the final say.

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
      B[Broker submission<br/>DOCX / PDF / XLSX]
    end
    B --> BLOB[(Azure Blob<br/>source files)]
    BLOB --> P[Parse · Segment · Normalise]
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

**Processing flow:** `ingest → parse → segment → normalise → clause comparison → red-line
detection → precedent retrieval → findings assembly → underwriter review → decision/feedback`.
Each stage emits a Kafka event and persists to the relevant store; on AKS every stage can
scale independently.

| Capability | Technology | Implementation |
|---|---|---|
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

## Quick Start

```bash
pip install -r requirements.txt

# 1. Bring up the local stack (Kafka, MongoDB, SQL Server, Azurite)
docker compose up -d

# 2. Configure credentials
cp .env.example .env        # fill in Azure OpenAI + Azure AI Search keys

# 3. Run the event-driven pipeline
python -m src.pipeline --output findings.json
```

The pipeline uploads sources to Blob, emits a Kafka event per stage, persists parsed
clauses + findings to MongoDB, writes an audit trail to Azure SQL, and retrieves
precedents through Azure AI Search.

**Cloud services required:** Azure OpenAI (chat + embeddings) and an Azure AI Search
service (free tier is sufficient). Blob / Kafka / Mongo / SQL run locally via Docker.

### Underwriter UI

```bash
cd angular-ui
npm install
npm start        # http://localhost:4200
```

The console shows findings sorted by severity, broker vs standard clause side-by-side
with the exact evidence highlighted, a precedent drawer with transferability warnings,
and per-finding Accept / Reject / Modify controls feeding an audit log.

## Project layout

| Path | Description |
|---|---|
| `src/pipeline.py` | Event-driven orchestrator (entry point) |
| `src/document_parser.py` | DOCX/PDF/XLSX parsing and clause segmentation |
| `src/clause_comparator.py` | Broker vs standard wording comparison |
| `src/red_line_detector.py` | Red-line breach detection from narrative rules |
| `src/precedent_retriever.py` | Prior-approval retrieval + relevance ranking |
| `src/findings_generator.py` | Findings assembly and reporting |
| `src/llm_client.py` | Azure OpenAI / OpenAI wrapper |
| `src/infra/` | Blob, Kafka, MongoDB, Azure SQL, Azure AI Search clients |
| `docker-compose.yml` | Local Kafka + MongoDB + SQL Server + Azurite |
| `k8s/` | AKS target-state deployment manifests |
| `angular-ui/` | Angular underwriter review console |

## How findings work

Each finding carries: `issue_type`, verbatim `evidence_broker` / `evidence_standard`
quotes (substring-verified against the source — unverifiable spans have confidence
capped), triggered red-line IDs, a precedent verdict, a recommended action, and a
0–1 confidence score. See `findings.json` for a full sample output.

> **Note:** sample input documents are not included in this repository. Point
> `src/config.py` at your own policy wordings, standard wordings, red-line list and
> prior approvals to run the pipeline.

## License

MIT
