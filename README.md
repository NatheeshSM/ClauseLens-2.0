
# ClauseLens 2.0 — Contract Intelligence & Risk Analysis

**An AI-assisted contract analysis application built with Python and FastAPI.**

ClauseLens helps freelancers and small businesses examine contracts, identify potentially risky clauses, search document evidence, and ask questions about contract content.

**Live Demo:** https://clauselens-2-0.onrender.com

**GitHub:** https://github.com/NatheeshSM/ClauseLens-2.0

> **Disclaimer:** ClauseLens is an informational contract analysis tool, not a substitute for advice from a qualified legal professional.

---

## Key Features

- **Multi-format document uploads:** Supports PDF, DOCX, and TXT.
- **Contract risk analysis:** Evaluates contract clauses against configurable commercial policies.
- **Deterministic policy checks:** Identifies potential issues involving payment terms, automatic renewal, liability, and governing jurisdiction.
- **Evidence verification:** Validates supporting quotations against extracted contract text.
- **AI-powered question answering:** Ask questions about analyzed contracts using OpenRouter integration.
- **Context-aware retrieval:** Retrieves relevant contract passages to support answers.
- **Evidence search:** Search for specific terms and clauses within analyzed documents.
- **Report generation:** Download analysis reports in PDF and DOCX formats.
- **Analysis history:** Review and delete previously analyzed documents.
- **Dashboard:** View statistics for the current visitor.
- **Anonymous sessions:** Isolates visitor data without requiring account registration.

## Application Screenshots

### Dashboard

![ClauseLens Dashboard](docs/images/dashboard.png)

### Contract Analysis and Risk Detection

![Contract Analysis Results](docs/images/analysis_result.png)

### AI Question Answering with Evidence

![AI Question Answering](docs/images/ai-qa.png)

## Technology Stack

| Area | Technologies |
|---|---|
| Backend | Python, FastAPI |
| Frontend | HTML, CSS, JavaScript |
| Document processing | PyMuPDF, python-docx |
| Database | SQLite |
| AI integration | OpenRouter API |
| Retrieval | BM25-based search, optional semantic search |
| PDF generation | ReportLab |
| Testing | Pytest |
| Deployment | Render |

## Application Architecture

```text
                 Browser
                    |
             HTML / CSS / JS
                    |
                 FastAPI
                    |
       +------------+-------------+
       |            |             |
 Document       Analysis       AI Question
 Processing     Pipeline       Answering
       |            |             |
       +------------+-------------+
                    |
             Evidence Search
                    |
             Report Generation
                    |
                 SQLite
                    |
           Session Isolation
```

## Project Structure

```text
clauselens/
├── api/
│   ├── __init__.py
│   └── main.py
├── frontend/
│   ├── index.html
│   ├── favicon.svg
│   ├── css/
│   └── js/
├── tests/
├── app.py
├── db.py
├── doc_parser.py
├── extractor.py
├── pipeline.py
├── retrieval.py
├── qna.py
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

### 2. Create and activate a virtual environment

```bash
python -m venv .venv
```

Windows PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure environment variables

Create a `.env` file using `.env.example` as a reference.

Configure the required session secret and, if AI-assisted question answering is needed, your OpenRouter API key.

Never commit `.env` files or API credentials to GitHub.

### 5. Start the application

```bash
uvicorn api.main:app --reload --host 127.0.0.1 --port 8000
```

Open:

http://127.0.0.1:8000

Health check:

http://127.0.0.1:8000/health

## API Overview

| Endpoint | Method | Purpose |
|---|---|---|
| `/health` | GET | Service health check |
| `/api/analyze` | POST | Upload and analyze a contract |
| `/api/dashboard/stats` | GET | Visitor dashboard statistics |
| `/api/analyses/{id}/search` | GET | Search contract evidence |
| `/api/analyses/{id}/ask` | POST | Ask questions about a contract |
| `/api/analyses/{id}` | DELETE | Delete an analysis |
| `/api/export/pdf` | POST | Generate a PDF report |
| `/api/export/docx` | POST | Generate a DOCX report |

## Testing

Run the automated test suite:

```bash
pytest -v
```

The test suite covers application APIs, database operations, retrieval, and AI question-answering evidence validation.

## Deployment

ClauseLens includes a `render.yaml` Blueprint configuration for deployment on Render.

Deployment overview:

1. Connect the GitHub repository to Render.
2. Create a Blueprint using `render.yaml`.
3. Configure the required environment variables.
4. Deploy the service.
5. Verify the application and health endpoint.

Live application:

https://clauselens-2-0.onrender.com

## Hosting and Privacy Limitations

The public demonstration uses Render's free hosting plan and SQLite storage at `/tmp/clauselens.db`.

- Database contents are temporary and may disappear after service restarts or redeployments.
- The hosted demonstration does not provide permanent document storage.
- Visitor analysis history is isolated through anonymous sessions.
- AI-assisted questions require a configured OpenRouter API key.
- Do not upload confidential, sensitive, or personally identifiable contracts to the public demonstration.

## Future Improvements

- More comprehensive contract clause detection.
- Improved retrieval and ranking for complex legal questions.
- Expanded automated evaluation using diverse contract samples.
- Persistent production-grade database storage.
- Additional document analysis and reporting capabilities.

---

**Built with Python, FastAPI, and AI-assisted document retrieval.**
