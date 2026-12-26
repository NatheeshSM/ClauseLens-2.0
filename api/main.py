import os
import tempfile
import logging
import io
import zipfile
import secrets

from dotenv import load_dotenv

# Load environment variables before importing modules that read them.
load_dotenv()

import embeddings

from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware
from pydantic import BaseModel, Field
from typing import Literal

import db
from doc_parser import parse_file
from pipeline import analyze
from report import generate_counter_proposal_docx, generate_pdf_report
from retrieval import hybrid_search_chunks
from qna import answer_contract_question
from rules import DEFAULT_POLICY


# --------------------------------------------------
# Configuration
# --------------------------------------------------

logger = logging.getLogger("clauselens.api")

SESSION_SECRET = os.getenv("CLAUSELENS_SESSION_SECRET")

if not SESSION_SECRET:
    raise RuntimeError(
        "CLAUSELENS_SESSION_SECRET must be configured before starting ClauseLens."
    )

HTTPS_ONLY = os.getenv("CLAUSELENS_HTTPS_ONLY", "false").lower() == "true"

ALLOWED_EXTENSIONS = {".pdf", ".docx", ".txt"}
MAX_FILE_SIZE = 15 * 1024 * 1024  # 15 MB

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRONTEND_DIR = os.path.join(BASE_DIR, "frontend")


# --------------------------------------------------
# Visitor session management
# --------------------------------------------------


def get_visitor_session_id(request: Request) -> str:
    """Get or create the anonymous visitor's session ID."""

    visitor_id = request.session.get("visitor_id")

    if not visitor_id:
        visitor_id = secrets.token_urlsafe(32)
        request.session["visitor_id"] = visitor_id

    return visitor_id


# --------------------------------------------------
# FastAPI application
# --------------------------------------------------

app = FastAPI(
    title="ClauseLens API",
    description="AI-powered contract analysis platform",
    version="2.0.0",
)

# Signed anonymous visitor sessions.
app.add_middleware(
    SessionMiddleware,
    secret_key=SESSION_SECRET,
    session_cookie="clauselens_session",
    max_age=60 * 60 * 24 * 7,
    same_site="lax",
    https_only=HTTPS_ONLY,
)

# CORS wraps session middleware.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5500",
        "http://127.0.0.1:5500",
    ],
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Content-Type"],
)


@app.get("/favicon.svg", include_in_schema=False)
async def favicon():
    return FileResponse(os.path.join(FRONTEND_DIR, "favicon.svg"))


# --------------------------------------------------
# Frontend static files
# --------------------------------------------------

app.mount(
    "/css",
    StaticFiles(directory=os.path.join(FRONTEND_DIR, "css")),
    name="css",
)

app.mount(
    "/js",
    StaticFiles(directory=os.path.join(FRONTEND_DIR, "js")),
    name="js",
)


# --------------------------------------------------
# Request models
# --------------------------------------------------


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1, max_length=2000)


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=500)
    history: list[ChatMessage] = Field(default_factory=list, max_length=10)


class ExportRequest(BaseModel):
    analysis_id: int = Field(..., ge=1)


# --------------------------------------------------
# File validation
# --------------------------------------------------


def validate_upload_content(content: bytes, extension: str):
    """Validate uploaded file signatures and basic document structure."""

    if extension == ".pdf":
        if b"%PDF-" not in content[:1024]:
            raise HTTPException(
                status_code=400,
                detail="Invalid PDF file. Please upload a valid PDF.",
            )

    elif extension == ".docx":
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                names = set(archive.namelist())

                if (
                    "[Content_Types].xml" not in names
                    or "word/document.xml" not in names
                ):
                    raise HTTPException(
                        status_code=400,
                        detail="Invalid DOCX document structure.",
                    )

                files = archive.infolist()

                if len(files) > 2000:
                    raise HTTPException(
                        status_code=400,
                        detail="DOCX contains too many internal files.",
                    )

                total_size = sum(item.file_size for item in files)

                if total_size > 100 * 1024 * 1024:
                    raise HTTPException(
                        status_code=400,
                        detail="DOCX uncompressed content is too large.",
                    )

                if any(
                    item.file_size > 50 * 1024 * 1024
                    or (
                        item.compress_size > 0
                        and item.file_size / item.compress_size > 100
                    )
                    for item in files
                ):
                    raise HTTPException(
                        status_code=400,
                        detail="DOCX contains suspicious compressed content.",
                    )

                if archive.testzip() is not None:
                    raise HTTPException(
                        status_code=400,
                        detail="DOCX archive is corrupted.",
                    )

        except zipfile.BadZipFile:
            raise HTTPException(
                status_code=400,
                detail="Invalid DOCX file.",
            )

    elif extension == ".txt":
        try:
            decoded = content.decode("utf-8")

            if "\x00" in decoded:
                raise ValueError("Null bytes are not allowed.")

        except (UnicodeDecodeError, ValueError):
            raise HTTPException(
                status_code=400,
                detail="Invalid text file. Please upload a valid UTF-8 TXT file.",
            )

    else:
        raise HTTPException(
            status_code=400,
            detail="Unsupported file format.",
        )


# --------------------------------------------------
# Public routes
# --------------------------------------------------


@app.get("/")
def home():
    return FileResponse(os.path.join(FRONTEND_DIR, "index.html"))


@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "application": "ClauseLens",
    }


# --------------------------------------------------
# Contract analysis
# --------------------------------------------------


@app.post("/api/analyze")
def analyze_contract(
    request: Request,
    file: UploadFile = File(...),
):
    visitor_id = get_visitor_session_id(request)

    filename = file.filename or "contract"
    extension = os.path.splitext(filename)[1].lower()

    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail="Only PDF, DOCX, and TXT files are supported.",
        )

    temp_path = None

    try:
        content = file.file.read(MAX_FILE_SIZE + 1)

        if not content:
            raise HTTPException(
                status_code=400,
                detail="Uploaded file is empty.",
            )

        if len(content) > MAX_FILE_SIZE:
            raise HTTPException(
                status_code=413,
                detail="File size must not exceed 15 MB.",
            )

        validate_upload_content(content, extension)

        with tempfile.NamedTemporaryFile(
            delete=False,
            suffix=extension,
        ) as temp_file:
            temp_file.write(content)
            temp_path = temp_file.name

        chunks = parse_file(temp_path)
        result = analyze(chunks, DEFAULT_POLICY)

        # Save the analysis under the current visitor.
        analysis_id = db.save_analysis(
            filename,
            chunks,
            result,
            DEFAULT_POLICY,
            owner_session_id=visitor_id,
        )

        # Optional embedding precomputation.
        if embeddings.EMBEDDINGS_ENABLED:
            try:
                document_id = db.get_document_id(
                    analysis_id,
                    owner_session_id=visitor_id,
                )

                embedding_chunks = [
                    {
                        "chunk_id": chunk.chunk_id,
                        "section": chunk.section,
                        "text": chunk.text,
                    }
                    for chunk in chunks
                ]

                embedding_texts = [
                    f"{chunk['section']} {chunk['text']}" for chunk in embedding_chunks
                ]

                vectors = embeddings.get_embeddings(embedding_texts)

                if vectors:
                    embeddings.save_embeddings(
                        document_id,
                        embedding_chunks,
                        vectors,
                    )

            except Exception:
                logger.warning(
                    "Optional embedding precomputation failed",
                    exc_info=True,
                )

        return {
            "analysis_id": analysis_id,
            "filename": filename,
            "status": "success",
            "summary": result.get("summary", ""),
            "findings": result.get("findings", []),
            "flags": [
                flag.to_dict() if hasattr(flag, "to_dict") else flag
                for flag in result.get("flags", [])
            ],
            "checks": result.get("checks", []),
            "stats": result.get("stats", {}),
        }

    except HTTPException:
        raise

    except Exception:
        logger.exception("Contract analysis failed")

        raise HTTPException(
            status_code=500,
            detail="Contract analysis failed. Please try again.",
        )

    finally:
        if temp_path and os.path.exists(temp_path):
            os.remove(temp_path)

        file.file.close()


# --------------------------------------------------
# PDF export
# --------------------------------------------------


@app.post("/api/export/pdf")
def export_pdf(
    request: Request,
    payload: ExportRequest,
):
    visitor_id = get_visitor_session_id(request)

    analysis = db.load_analysis(
        payload.analysis_id,
        owner_session_id=visitor_id,
    )

    if not analysis:
        raise HTTPException(
            status_code=404,
            detail="Analysis not found.",
        )

    run_data = {
        "name": analysis.get("name", "Contract Document"),
        "summary": analysis.get("summary", "Analysis completed."),
        "stats": analysis.get("stats", {}),
        "checks": analysis.get("checks", []),
        "flags": analysis.get("flags", []),
    }

    try:
        pdf_bytes = generate_pdf_report(run_data)

        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={
                "Content-Disposition": ('attachment; filename="ClauseLens_Report.pdf"'),
            },
        )

    except Exception as exc:
        logger.exception("PDF export failed")

        raise HTTPException(
            status_code=500,
            detail="PDF export failed.",
        ) from exc


# --------------------------------------------------
# DOCX export
# --------------------------------------------------


@app.post("/api/export/docx")
def export_docx(
    request: Request,
    payload: ExportRequest,
):
    visitor_id = get_visitor_session_id(request)

    analysis = db.load_analysis(
        payload.analysis_id,
        owner_session_id=visitor_id,
    )

    if not analysis:
        raise HTTPException(
            status_code=404,
            detail="Analysis not found.",
        )

    run_data = {
        "name": analysis.get("name", "Contract Document"),
        "summary": analysis.get("summary", "Analysis completed."),
        "stats": analysis.get("stats", {}),
        "checks": analysis.get("checks", []),
        "flags": analysis.get("flags", []),
    }

    try:
        docx_bytes = generate_counter_proposal_docx(run_data)

        return Response(
            content=docx_bytes,
            media_type=(
                "application/vnd.openxmlformats-officedocument."
                "wordprocessingml.document"
            ),
            headers={
                "Content-Disposition": (
                    'attachment; filename="ClauseLens_Counter_Proposal.docx"'
                ),
            },
        )

    except Exception as exc:
        logger.exception("DOCX export failed")

        raise HTTPException(
            status_code=500,
            detail="DOCX export failed.",
        ) from exc


# --------------------------------------------------
# Contract search
# --------------------------------------------------


@app.get("/api/analyses/{analysis_id}/search")
def search_analysis(
    request: Request,
    analysis_id: int,
    q: str = Query(..., min_length=1, max_length=500),
    limit: int = Query(5, ge=1, le=20),
):
    visitor_id = get_visitor_session_id(request)

    analysis = db.load_analysis_context(
        analysis_id,
        owner_session_id=visitor_id,
    )

    if not analysis:
        raise HTTPException(
            status_code=404,
            detail="Analysis not found.",
        )

    results = hybrid_search_chunks(
        analysis.get("chunks", []),
        q,
        doc_id=analysis["doc_id"],
        limit=limit,
    )

    return {
        "analysis_id": analysis_id,
        "filename": analysis["name"],
        "query": q,
        "result_count": len(results),
        "results": results,
    }


# --------------------------------------------------
# Contract Q&A
# --------------------------------------------------


@app.post("/api/analyses/{analysis_id}/ask")
def ask_contract_question(
    request: Request,
    analysis_id: int,
    payload: AskRequest,
):
    visitor_id = get_visitor_session_id(request)

    question = payload.question.strip()

    if not question:
        raise HTTPException(
            status_code=422,
            detail="Question cannot be empty.",
        )

    analysis = db.load_analysis_context(
        analysis_id,
        owner_session_id=visitor_id,
    )

    if not analysis:
        raise HTTPException(
            status_code=404,
            detail="Analysis not found.",
        )

    if not os.getenv("OPENROUTER_API_KEY"):
        raise HTTPException(
            status_code=503,
            detail="OpenRouter API key is not configured.",
        )

    history = [message.model_dump() for message in payload.history[-10:]]

    retrieval_query = question

    previous_user_questions = [
        message["content"] for message in history if message["role"] == "user"
    ]

    if len(question.split()) <= 4 and previous_user_questions:
        retrieval_query = previous_user_questions[-1] + " " + question

    relevant_chunks = hybrid_search_chunks(
        analysis.get("chunks", []),
        retrieval_query,
        doc_id=analysis["doc_id"],
        limit=5,
    )

    if not relevant_chunks:
        return {
            "analysis_id": analysis_id,
            "filename": analysis["name"],
            "question": question,
            "answer": (
                "I couldn't find relevant contract evidence to answer this question."
            ),
            "citations": [],
            "evidence_count": 0,
        }

    try:
        result = answer_contract_question(
            question,
            relevant_chunks,
            history=history,
        )

        return {
            "analysis_id": analysis_id,
            "filename": analysis["name"],
            "question": question,
            "answer": result["answer"],
            "citations": result["citations"],
            "evidence_count": len(relevant_chunks),
        }

    except Exception:
        logger.exception("Contract Q&A request failed")

        raise HTTPException(
            status_code=502,
            detail="Unable to generate an answer. Please try again.",
        )


# --------------------------------------------------
# Contract library and analysis history
# --------------------------------------------------


@app.get("/api/analyses")
def get_analysis_history(
    request: Request,
    q: str = Query(default="", max_length=200),
):
    visitor_id = get_visitor_session_id(request)

    try:
        analyses = db.list_analyses(
            search=q,
            owner_session_id=visitor_id,
        )

        return {
            "count": len(analyses),
            "analyses": analyses,
        }

    except Exception:
        logger.exception("Analysis history retrieval failed")

        raise HTTPException(
            status_code=500,
            detail="Unable to retrieve analysis history.",
        )


# --------------------------------------------------
# Retrieve one saved analysis
# --------------------------------------------------


@app.get("/api/analyses/{analysis_id}")
def get_saved_analysis(
    request: Request,
    analysis_id: int,
):
    visitor_id = get_visitor_session_id(request)

    analysis = db.load_analysis(
        analysis_id,
        owner_session_id=visitor_id,
    )

    if not analysis:
        raise HTTPException(
            status_code=404,
            detail="Analysis not found.",
        )

    return {
        "analysis_id": analysis["aid"],
        "filename": analysis["name"],
        "created_at": analysis.get("created_at"),
        "summary": analysis.get("summary"),
        "policy": analysis.get("policy"),
        "stats": analysis.get("stats"),
        "checks": analysis.get("checks"),
        "flags": analysis.get("flags"),
        "findings": analysis.get("findings"),
        "chunks": analysis.get("chunks", []),
    }


# --------------------------------------------------
# Delete a saved analysis
# --------------------------------------------------


@app.delete("/api/analyses/{analysis_id}")
def remove_saved_analysis(
    request: Request,
    analysis_id: int,
):
    visitor_id = get_visitor_session_id(request)

    deleted = db.delete_analysis(
        analysis_id,
        owner_session_id=visitor_id,
    )

    if not deleted:
        raise HTTPException(
            status_code=404,
            detail="Analysis not found.",
        )

    return {
        "success": True,
        "message": "Analysis deleted successfully.",
        "analysis_id": analysis_id,
    }


# --------------------------------------------------
# Visitor-specific dashboard statistics
# --------------------------------------------------


@app.get("/api/dashboard/stats")
def get_dashboard_statistics(request: Request):
    visitor_id = get_visitor_session_id(request)

    try:
        return db.get_portfolio_stats(
            owner_session_id=visitor_id,
        )

    except Exception:
        logger.exception("Dashboard statistics retrieval failed")

        raise HTTPException(
            status_code=500,
            detail="Unable to retrieve dashboard statistics.",
        )
