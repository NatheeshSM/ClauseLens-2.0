import os
import tempfile
import logging
import io
import zipfile

from dotenv import load_dotenv

# Load environment variables before importing modules that read them.
load_dotenv()

import embeddings

logger = logging.getLogger("clauselens.api")

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field, field_validator
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from typing import Literal

import db
from doc_parser import parse_file
from pipeline import analyze
from report import generate_counter_proposal_docx, generate_pdf_report
from retrieval import search_chunks, hybrid_search_chunks
from qna import answer_contract_question
from rules import DEFAULT_POLICY


app = FastAPI(
    title="ClauseLens API",
    description="AI-powered contract analysis platform",
    version="2.0.0",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5500",
        "http://127.0.0.1:5500",
    ],
    allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Content-Type"],
)
ALLOWED_EXTENSIONS = {".pdf", ".docx", ".txt"}
MAX_FILE_SIZE = 15 * 1024 * 1024  # 15 MB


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


BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRONTEND_DIR = os.path.join(BASE_DIR, "frontend")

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


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1, max_length=2000)


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=500)
    history: list[ChatMessage] = Field(default_factory=list, max_length=10)


@app.get("/")
def home():
    return FileResponse(os.path.join(FRONTEND_DIR, "index.html"))


@app.get("/health")
def health_check():
    return {"status": "healthy", "application": "ClauseLens"}


@app.post("/api/analyze")
def analyze_contract(file: UploadFile = File(...)):
    filename = file.filename or "contract"
    extension = os.path.splitext(filename)[1].lower()

    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400, detail="Only PDF, DOCX, and TXT files are supported."
        )

    temp_path = None

    try:
        content = file.file.read(MAX_FILE_SIZE + 1)

        if not content:
            raise HTTPException(status_code=400, detail="Uploaded file is empty.")

        if len(content) > MAX_FILE_SIZE:
            raise HTTPException(
                status_code=413, detail="File size must not exceed 15 MB."
            )
        validate_upload_content(content, extension)

        with tempfile.NamedTemporaryFile(delete=False, suffix=extension) as temp_file:
            temp_file.write(content)
            temp_path = temp_file.name

        chunks = parse_file(temp_path)
        result = analyze(chunks, DEFAULT_POLICY)
        analysis_id = db.save_analysis(
            filename,
            chunks,
            result,
            DEFAULT_POLICY,
        )
        if embeddings.EMBEDDINGS_ENABLED:
            try:
                document_id = db.get_document_id(analysis_id)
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


@app.post("/api/export/pdf")
def export_pdf(payload: dict):
    try:
        run_data = dict(payload)
        run_data.setdefault("name", run_data.get("filename", "Contract"))

        pdf_bytes = generate_pdf_report(run_data)

        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={
                "Content-Disposition": 'attachment; filename="clauselens-audit-report.pdf"'
            },
        )
    except Exception:
        logger.exception("PDF export failed")
        raise HTTPException(
            status_code=500,
            detail="PDF export failed. Please try again.",
        )


@app.get("/api/analyses/{analysis_id}/search")
def search_analysis(
    analysis_id: int,
    q: str = Query(..., min_length=1, max_length=500),
    limit: int = Query(5, ge=1, le=20),
):
    analysis = db.load_analysis_context(analysis_id)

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


@app.post("/api/analyses/{analysis_id}/ask")
def ask_contract_question(
    analysis_id: int,
    payload: AskRequest,
):
    question = payload.question.strip()

    if not question:
        raise HTTPException(
            status_code=422,
            detail="Question cannot be empty.",
        )

    analysis = db.load_analysis_context(analysis_id)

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

    # Convert validated conversation history into dictionaries.
    history = [message.dict() for message in payload.history[-10:]]

    # Use the previous user question to interpret short follow-ups.
    retrieval_query = question

    previous_user_questions = [
        message["content"] for message in history if message["role"] == "user"
    ]

    if len(question.split()) <= 4 and previous_user_questions:
        retrieval_query = previous_user_questions[-1] + " " + question

    # Retrieve fresh contract evidence for this question.
    relevant_chunks = hybrid_search_chunks(
        analysis.get("chunks", []),
        retrieval_query,
        doc_id=analysis["doc_id"],
        limit=5,
    )
    # Do not call the AI when no relevant evidence exists.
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


@app.post("/api/export/docx")
def export_docx(payload: dict):
    try:
        run_data = dict(payload)
        run_data.setdefault("name", run_data.get("filename", "Contract"))

        docx_bytes = generate_counter_proposal_docx(run_data)

        return Response(
            content=docx_bytes,
            media_type=(
                "application/vnd.openxmlformats-officedocument."
                "wordprocessingml.document"
            ),
            headers={
                "Content-Disposition": (
                    'attachment; filename="clauselens-counter-proposal.docx"'
                )
            },
        )

    except Exception:
        logger.exception("DOCX export failed")
        raise HTTPException(
            status_code=500,
            detail="DOCX export failed. Please try again.",
        )


# --------------------------------------------------
# Milestone 8: Contract Library and Analysis History
# --------------------------------------------------


@app.get("/api/analyses")
def get_analysis_history(q: str = Query(default="", max_length=200)):
    """Return previously saved contract analyses."""
    try:
        analyses = db.list_analyses(search=q)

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


@app.get("/api/analyses/{analysis_id}")
def get_saved_analysis(analysis_id: int):
    """Retrieve a previously saved contract analysis."""
    analysis = db.load_analysis(analysis_id)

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


@app.delete("/api/analyses/{analysis_id}")
def remove_saved_analysis(analysis_id: int):
    """Delete a saved contract analysis."""
    deleted = db.delete_analysis(analysis_id)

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


@app.get("/api/dashboard/stats")
def get_dashboard_statistics():
    """Return overall contract library statistics."""
    try:
        return db.get_portfolio_stats()
    except Exception:
        logger.exception("Dashboard statistics retrieval failed")
        raise HTTPException(
            status_code=500,
            detail="Unable to retrieve dashboard statistics.",
        )
