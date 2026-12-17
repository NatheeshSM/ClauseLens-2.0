import os
import tempfile

from fastapi import FastAPI, File, HTTPException, UploadFile

from doc_parser import parse_file
from pipeline import analyze
from rules import DEFAULT_POLICY

app = FastAPI(
    title="ClauseLens API",
    description="AI-powered contract analysis platform",
    version="2.0.0",
)

ALLOWED_EXTENSIONS = {".pdf", ".docx", ".txt"}
MAX_FILE_SIZE = 15 * 1024 * 1024  # 15 MB


@app.get("/")
def home():
    return {
        "message": "Welcome to ClauseLens API",
        "status": "running",
        "version": "2.0.0",
    }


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

        with tempfile.NamedTemporaryFile(delete=False, suffix=extension) as temp_file:
            temp_file.write(content)
            temp_path = temp_file.name

        chunks = parse_file(temp_path)
        result = analyze(chunks, DEFAULT_POLICY, mode="offline")

        return {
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

    except Exception as error:
        raise HTTPException(
            status_code=500, detail=f"Contract analysis failed: {str(error)}"
        )

    finally:
        if temp_path and os.path.exists(temp_path):
            os.remove(temp_path)
        file.file.close()
