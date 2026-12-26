from fastapi import APIRouter, Depends, UploadFile, File, HTTPException
from interview_agent.api.deps import get_importer
from interview_agent.api.schemas.ingestion import ImportResultResponse, ImportTextRequest
from interview_agent.ingestion.importer import Importer
from interview_agent.utils.logger import logger

router = APIRouter(prefix="/api/ingestion", tags=["ingestion"])

ALLOWED_EXTENSIONS = {".md", ".txt", ".markdown", ".docx"}


@router.post("/upload", response_model=ImportResultResponse)
async def upload_file(
    file: UploadFile = File(...),
    importer: Importer = Depends(get_importer),
):
    """Upload a file and import it into RAG.

    Supports: .md, .txt, .docx
    The file will be auto-detected as conversation or knowledge document.
    """
    if not file.filename:
        raise HTTPException(status_code=400, detail="No filename provided")

    # Check extension
    ext = "." + file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type: {ext}. Allowed: {', '.join(ALLOWED_EXTENSIONS)}"
        )

    # Read file content
    content_bytes = await file.read()

    # Save to uploads directory
    upload_path = f"data/uploads/{file.filename}"
    with open(upload_path, "wb") as f:
        f.write(content_bytes)

    logger.info(f"File uploaded: {file.filename} ({len(content_bytes)} bytes)")

    # For .docx, use the file path directly (parser handles it)
    # For .md/.txt, parse from text
    if ext == ".docx":
        result = await importer.import_file(upload_path)
    else:
        text = content_bytes.decode("utf-8")
        result = await importer.import_text(text, source_name=file.filename)

    return ImportResultResponse(**result.to_dict())


@router.post("/text", response_model=ImportResultResponse)
async def import_text(
    req: ImportTextRequest,
    importer: Importer = Depends(get_importer),
):
    """Import text content directly into RAG."""
    result = await importer.import_text(req.content, req.source_name)
    return ImportResultResponse(**result.to_dict())


@router.post("/preview")
async def preview_file(
    file: UploadFile = File(...),
    importer: Importer = Depends(get_importer),
):
    """Preview how a file will be parsed before importing.

    Returns detected document type, sections/conversations, and content preview.
    """
    if not file.filename:
        raise HTTPException(status_code=400, detail="No filename provided")

    ext = "." + file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type: {ext}. Allowed: {', '.join(ALLOWED_EXTENSIONS)}"
        )

    content_bytes = await file.read()
    upload_path = f"data/uploads/{file.filename}"
    with open(upload_path, "wb") as f:
        f.write(content_bytes)

    preview = await importer.preview_document(upload_path)
    return preview
