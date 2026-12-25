# ClauseLens 2.0 — Contract Intelligence & Risk Analysis

ClauseLens is a Python-based contract analysis application that helps freelancers and small businesses identify potentially risky contract clauses.

It combines deterministic policy checks, source-verified evidence, document search, AI-assisted contract questions, and downloadable reports.

## Features

- **Multi-format uploads:** PDF, DOCX, and TXT.
- **Contract analysis:** Evaluates clauses against configurable commercial policies.
- **Deterministic risk checks:** Identifies potential issues involving payment terms, automatic renewal, liability, and jurisdiction.
- **Evidence verification:** Checks extracted quotations against original document text.
- **Document search:** Search within analyzed contracts.
- **AI-assisted Q&A:** Ask questions about contract content using optional OpenRouter integration.
- **Reports:** Export PDF and DOCX reports.
- **Analysis history:** Review and delete previous analyses.
- **Dashboard:** View statistics for the current visitor.
- **Anonymous sessions:** Browser-based visitor history isolation without registration.

## Technology Stack

| Component | Technology |
|---|---|
| Backend | Python, FastAPI |
| Frontend | HTML, CSS, JavaScript |
| Document processing | PyMuPDF, python-docx |
| Database | SQLite |
| AI integration | OpenRouter API |
| PDF reporting | ReportLab |
| Testing | Pytest |
| Deployment | Render |

## Architecture

```text
Browser
   |
HTML / CSS / JavaScript
   |
FastAPI
   |
   +-- Document Processing
   +-- Analysis Pipeline
   +-- Q&A and Search
   +-- Report Generation
   |
SQLite Database
   |
Visitor Session Isolation
```

## Project Structure

```text
clauselens/
├── api/
│   ├── __init__.py
│   └── main.py
├── frontend/
│   ├── index.html
│   ├── css/
│   └── js/
├── tests/
│   ├── test_api.py
│   ├── test_db.py
│   └── test_qna.py
├── app.py
├── db.py
├── doc_parser.py
├── extractor.py
├── pipeline.py
├── report.py
├── rules.py
├── verifier.py
├── requirements.txt
├── render.yaml
├── .env.example
└── README.md
```

## Run Locally

### 1. Clone the repository

```bash
git clone https://github.com/NatheeshSM/ClauseLens-2.0.git
cd ClauseLens-2.0
```

### 2. Create a virtual environment

```bash
python -m venv .venv
```

Windows activation:

```powershell
.\.venv\Scripts\Activate.ps1
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure environment variables

Create a `.env` file using `.env.example` as a reference.

Configure a secure `CLAUSELENS_SESSION_SECRET`.

For AI-assisted contract questions, configure `OPENROUTER_API_KEY`.

Never commit `.env` or API credentials to GitHub.

### 5. Start the application

```bash
uvicorn api.main:app --reload --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000

Health check: http://127.0.0.1:8000/health

## API Overview

| Endpoint | Method | Purpose |
|---|---|---|
| `/health` | GET | Service health check |
| `/api/analyze` | POST | Upload and analyze a contract |
| `/api/dashboard/stats` | GET | Visitor dashboard statistics |
| `/api/analyses/{id}/search` | GET | Search an analyzed document |
| `/api/analyses/{id}/ask` | POST | Ask questions about a document |
| `/api/analyses/{id}` | DELETE | Delete an analysis |
| `/api/export/pdf` | POST | Export PDF report |
| `/api/export/docx` | POST | Export DOCX report |

## Testing

Run the automated test suite:

```bash
pytest -v
```

Tests cover API behavior, database operations, visitor isolation, and contract Q&A.

## Deployment — Render

The repository includes a `render.yaml` Blueprint configuration.

1. Push the project to GitHub.
2. Sign in to Render.
3. Create a new Blueprint and select the repository.
4. Review the service configuration.
5. Provide `OPENROUTER_API_KEY` through Render environment settings if AI-assisted Q&A is required.
6. Deploy the application.
7. Verify the deployed frontend and `/health` endpoint.

The deployment uses HTTPS-only session cookies and a generated session secret.

### Free Hosting Limitations

The free deployment uses SQLite at `/tmp/clauselens.db`.

- Database contents are temporary and may disappear after restarts, redeploy