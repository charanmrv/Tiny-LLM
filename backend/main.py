
import os
import re
import uuid
import json
import html
import mimetypes
import time
import logging
from pathlib import Path
from typing import Optional

import chromadb
import ollama
import pymupdf as fitz
from docx import Document
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse, HTMLResponse
from pydantic import BaseModel
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
from sentence_transformers import SentenceTransformer

from ocr_diagrams import process_document, ASSETS_DIR


# ==================================================
# CONFIGURATION
# ==================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)
logger = logging.getLogger("tinyllm")

BASE_DIR = Path(__file__).resolve().parent.parent
TINYLLM_DIR = (
    Path(os.environ["TINYLLM_DATA_DIR"]) / "tinyllm"
    if os.environ.get("TINYLLM_DATA_DIR")
    else BASE_DIR / "tinyllm"
)
SYLLABUS_DIR = TINYLLM_DIR / "syllabus"
VECTOR_DB_DIR = TINYLLM_DIR / "vector_db" / "chroma"
EMBEDDING_MODEL_DIR = TINYLLM_DIR / "models" / "embedding"

for folder in (SYLLABUS_DIR, VECTOR_DB_DIR, ASSETS_DIR):
    folder.mkdir(parents=True, exist_ok=True)

ALLOWED_EXTENSIONS = {
    ".pdf", ".docx", ".txt",
    ".png", ".jpg", ".jpeg",
    ".webp", ".tif", ".tiff"
}

OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2")
OLLAMA_KEEP_ALIVE = "30m"

OLLAMA_OPTIONS = {
    "temperature": 0.1,
    "num_ctx": 2048,
    "num_thread": 4,
    "num_batch": 64,
}

MARKS_CONFIG = {
    2: {"chunks": 2, "tokens": 120},
    5: {"chunks": 3, "tokens": 360},
    10: {"chunks": 5, "tokens": 650},
    15: {"chunks": 6, "tokens": 850},
}


# ==================================================
# FASTAPI
# ==================================================

app = FastAPI(
    title="Tiny LLM API",
    description="Offline VTU Academic Learning Platform",
    version="3.4.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://localhost:5174",
        "http://localhost:5175",
        "http://127.0.0.1:5173",
        "http://127.0.0.1:5174",
        "http://127.0.0.1:5175",
        "null",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ==================================================
# AI ENGINE
# ==================================================

embedding_model = None
collection = None
chroma_client = None


def get_engine():
    global embedding_model, collection, chroma_client

    started = time.perf_counter()

    if embedding_model is None:
        required_files = (
            EMBEDDING_MODEL_DIR / "config.json",
            EMBEDDING_MODEL_DIR / "model.safetensors",
            EMBEDDING_MODEL_DIR / "modules.json",
        )
        if not all(path.is_file() for path in required_files):
            raise RuntimeError(
                "Local embedding model is incomplete: "
                f"{EMBEDDING_MODEL_DIR}"
            )

        import torch
        torch.set_num_threads(2)

        embedding_model = SentenceTransformer(
            str(EMBEDDING_MODEL_DIR),
            device="cpu",
            local_files_only=True,
        )

    if collection is None:
        chroma_client = chromadb.PersistentClient(
            path=str(VECTOR_DB_DIR)
        )
        collection = chroma_client.get_or_create_collection(
            name="tiny_llm_vtu"
        )

    return embedding_model, collection, time.perf_counter() - started


def generate_embedding(model, text):
    started = time.perf_counter()

    embedding = model.encode(
        [text],
        show_progress_bar=False,
        convert_to_numpy=True
    ).tolist()[0]

    return embedding, time.perf_counter() - started


def generate_answer(messages, max_tokens=300):
    options = {
        **OLLAMA_OPTIONS,
        "num_predict": max_tokens,
    }

    started = time.perf_counter()

    response = ollama.chat(
        model=OLLAMA_MODEL,
        messages=messages,
        stream=False,
        keep_alive=OLLAMA_KEEP_ALIVE,
        options=options,
    )

    return response, time.perf_counter() - started


def get_metric(response, key):
    try:
        if isinstance(response, dict):
            return response.get(key, 0) or 0
        return getattr(response, key, 0) or 0
    except Exception:
        return 0


def build_performance_report(
    total_seconds,
    engine_seconds=0,
    embedding_seconds=0,
    retrieval_seconds=0,
    ollama_seconds=0,
    response=None,
    generation_seconds=None,
):
    prompt_tokens = get_metric(response, "prompt_eval_count")
    generated_tokens = get_metric(response, "eval_count")

    prompt_eval_ns = get_metric(response, "prompt_eval_duration")
    generation_ns = get_metric(response, "eval_duration")

    prompt_eval_seconds = prompt_eval_ns / 1_000_000_000
    measured_generation_seconds = generation_ns / 1_000_000_000

    if generation_seconds is None:
        generation_seconds = (
            measured_generation_seconds or max(0, ollama_seconds - prompt_eval_seconds)
        )

    tokens_per_second = (
        generated_tokens / generation_seconds
        if generated_tokens and generation_seconds > 0
        else 0
    )

    return {
        "total_seconds": round(total_seconds, 3),
        "engine_initialization_seconds": round(engine_seconds, 3),
        "embedding_seconds": round(embedding_seconds, 3),
        "retrieval_seconds": round(retrieval_seconds, 3),
        "ollama_total_seconds": round(ollama_seconds, 3),
        "prompt_evaluation_seconds": round(prompt_eval_seconds, 3),
        "generation_seconds": round(generation_seconds, 3),
        "prompt_tokens": prompt_tokens,
        "generated_tokens": generated_tokens,
        "generation_tokens_per_second": round(tokens_per_second, 2),
    }


def log_performance(report):
    logger.info("PERFORMANCE REPORT: %s", json.dumps(report))


# ==================================================
# TEXT EXTRACTION AND CHUNKING
# ==================================================

def extract_text(filepath: Path) -> str:
    extension = filepath.suffix.lower()

    try:
        if extension == ".pdf":
            with fitz.open(str(filepath)) as pdf:
                return "\n".join(page.get_text("text") for page in pdf)

        if extension == ".docx":
            document = Document(str(filepath))
            return "\n".join(
                paragraph.text for paragraph in document.paragraphs
            )

        if extension == ".txt":
            return filepath.read_text(
                encoding="utf-8",
                errors="replace"
            )

        raise ValueError("Unsupported file format.")

    except Exception as error:
        raise ValueError(f"Could not read document: {error}") from error


def chunk_text(text: str, chunk_size=800, overlap=100):
    chunks = []
    step = chunk_size - overlap
    start = 0

    while start < len(text):
        chunk = text[start:start + chunk_size].strip()
        if chunk:
            chunks.append(chunk)
        start += step

    return chunks


def safe_folder_name(value: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]", "_", value.strip())
    return cleaned[:60] or "Uncategorised"


# ==================================================
# DOCUMENT INDEXING
# ==================================================

def index_document(filepath: Path, year: str, semester: str, subject: str):
    model, db, _ = get_engine()
    pages = process_document(filepath)

    all_chunks = []
    all_metadata = []

    relative_path = str(filepath.relative_to(SYLLABUS_DIR))
    source = filepath.name

    for page_data in pages:
        page_text = page_data.get("text", "").strip()
        if not page_text:
            continue

        chunks = chunk_text(page_text)

        diagram_ids = ",".join(
            item["id"] for item in page_data.get("diagrams", [])
        )

        for chunk in chunks:
            all_chunks.append(chunk)
            all_metadata.append({
                "year": year,
                "semester": semester,
                "subject": subject,
                "source": source,
                "relative_path": relative_path,
                "page": int(page_data["page"]),
                "diagram_ids": diagram_ids,
            })

    if not all_chunks:
        # The file may have replaced an older indexed version.
        # Remove stale chunks so the tutor cannot use outdated content.
        db.delete(where={"relative_path": relative_path})
        raise ValueError(
            "No confidently readable text was found. "
            "The uploaded file remains saved in the Library for viewing."
        )

    embeddings = model.encode(
        all_chunks,
        show_progress_bar=False,
        convert_to_numpy=True
    ).tolist()

    db.delete(where={"relative_path": relative_path})

    for start in range(0, len(all_chunks), 100):
        end = start + 100

        db.add(
            documents=all_chunks[start:end],
            embeddings=embeddings[start:end],
            metadatas=all_metadata[start:end],
            ids=[str(uuid.uuid4()) for _ in all_chunks[start:end]]
        )

    return len(all_chunks)


# ==================================================
# REQUEST MODELS
# ==================================================

class ChatRequest(BaseModel):
    query: str
    subject: Optional[str] = None
    document: Optional[str] = None
    marks: Optional[int] = 5


class QuestionPaperRequest(BaseModel):
    subject: Optional[str] = None
    module: Optional[str] = None
    marks: int = 5
    question_count: int = 5


# ==================================================
# HEALTH
# ==================================================

@app.get("/")
def home():
    return {
        "message": "Welcome to Tiny LLM",
        "version": "3.4.0",
        "model": OLLAMA_MODEL,
    }


@app.get("/api/health")
def health():
    try:
        _, db, _ = get_engine()
        return {
            "status": "success",
            "message": "Tiny LLM API is running",
            "database": "connected",
            "chunks": db.count(),
            "model": OLLAMA_MODEL,
            "model_keep_alive": OLLAMA_KEEP_ALIVE,
        }
    except Exception as error:
        raise HTTPException(
            status_code=500,
            detail=f"AI engine initialization failed: {error}"
        )


# ==================================================
# DIAGRAMS
# ==================================================

@app.get("/api/diagrams/{diagram_id}")
def get_diagram(diagram_id: str):
    if not re.fullmatch(r"[a-f0-9]{32}", diagram_id):
        raise HTTPException(status_code=400, detail="Invalid diagram ID")

    filepath = ASSETS_DIR / f"{diagram_id}.png"

    if not filepath.is_file():
        raise HTTPException(status_code=404, detail="Diagram not found")

    return FileResponse(filepath, media_type="image/png")


# ==================================================
# LIBRARY UPLOAD
# ==================================================

@app.post("/api/library/upload")
async def upload_document(
    file: UploadFile = File(...),
    year: str = Form("Year_3"),
    semester: str = Form("Sem_5"),
    subject: str = Form("General"),
):
    filename = Path(file.filename or "document").name
    extension = Path(filename).suffix.lower()

    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail="Unsupported file format."
        )

    year_folder = safe_folder_name(year)
    semester_folder = safe_folder_name(semester)
    subject_folder = safe_folder_name(subject)

    destination = (
        SYLLABUS_DIR / year_folder / semester_folder / subject_folder
    )
    destination.mkdir(parents=True, exist_ok=True)
    filepath = destination / filename

    try:
        contents = await file.read()

        if not contents:
            raise HTTPException(
                status_code=400,
                detail="The uploaded file is empty."
            )

        filepath.write_bytes(contents)

        chunk_count = index_document(
            filepath,
            year_folder,
            semester_folder,
            subject_folder
        )

        return {
            "status": "success",
            "message": "Document processed and indexed successfully.",
            "filename": filename,
            "subject": subject_folder,
            "relative_path": str(filepath.relative_to(SYLLABUS_DIR)),
            "chunks": chunk_count,
        }

    except HTTPException:
        raise
    except ValueError as error:
        raise HTTPException(
            status_code=422,
            detail=str(error)
        )
    except Exception as error:
        raise HTTPException(
            status_code=500,
            detail=f"Document indexing failed: {error}"
        )


# ==================================================
# LIBRARY DOCUMENT LIST
# ==================================================

@app.get("/api/library/documents")
def list_documents():
    try:
        _, db, _ = get_engine()
        result = db.get(include=["metadatas"])

        documents = {}

        for metadata in result.get("metadatas", []):
            if not metadata:
                continue

            relative_path = metadata.get("relative_path")
            if not relative_path:
                continue

            documents[relative_path] = {
                "filename": metadata.get("source", ""),
                "year": metadata.get("year", ""),
                "semester": metadata.get("semester", ""),
                "subject": metadata.get("subject", ""),
                "relative_path": relative_path,
            }

        return {
            "status": "success",
            "documents": list(documents.values()),
            "total": len(documents),
        }

    except Exception as error:
        raise HTTPException(
            status_code=500,
            detail=f"Could not load library: {error}"
        )



@app.delete("/api/library/documents/{relative_path:path}")
def delete_library_document(relative_path: str):
    """Delete an uploaded library file and all its indexed chunks."""
    root = SYLLABUS_DIR.resolve()
    cleaned_path = relative_path.replace("\\\\", "/").lstrip("/")
    filepath = (root / cleaned_path).resolve()

    try:
        filepath.relative_to(root)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid document path")

    if not filepath.is_file():
        raise HTTPException(status_code=404, detail="Document not found")

    try:
        _, db, _ = get_engine()

        # Match stored paths after normalizing Windows and URL separators.
        indexed = db.get(include=["metadatas"])
        stored_paths = {
            item.get("relative_path")
            for item in (indexed.get("metadatas") or [])
            if item and item.get("relative_path")
            and item["relative_path"].replace("\\\\", "/").lstrip("/") == cleaned_path
        }

        for stored_path in stored_paths:
            db.delete(where={"relative_path": stored_path})

        filepath.unlink()

        return {
            "status": "success",
            "message": "Document and indexed chunks deleted.",
            "relative_path": cleaned_path,
        }

    except HTTPException:
        raise
    except Exception as error:
        raise HTTPException(
            status_code=500,
            detail=f"Document deletion failed: {error}"
        )


@app.get("/api/library/view/{relative_path:path}")
def view_library_document(relative_path: str):
    """
    Safely preview an uploaded document from the local study library.
    Supports PDF, images, TXT and DOCX.
    """
    root = SYLLABUS_DIR.resolve()

    # Accept paths stored by both Windows and Unix-style indexing.
    cleaned_path = relative_path.replace("\\", "/").lstrip("/")
    filepath = (root / cleaned_path).resolve()

    try:
        filepath.relative_to(root)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid document path")

    if not filepath.is_file():
        raise HTTPException(status_code=404, detail="Document not found")

    extension = filepath.suffix.lower()

    if extension == ".docx":
        try:
            document = Document(filepath)
            paragraphs = [
                paragraph.text.strip()
                for paragraph in document.paragraphs
                if paragraph.text.strip()
            ]

            body = "".join(
                f"<p>{html.escape(paragraph)}</p>"
                for paragraph in paragraphs
            )

            if not body:
                body = "<p>This Word document contains no readable paragraphs.</p>"

            page = f"""<!doctype html>
<html>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(filepath.name)}</title>
<style>
body {{
    font-family: Arial, sans-serif;
    line-height: 1.7;
    max-width: 900px;
    margin: 35px auto;
    padding: 0 24px;
    color: #202938;
    background: #ffffff;
}}
h2 {{ overflow-wrap: anywhere; }}
p {{ white-space: pre-wrap; }}
</style>
</head>
<body>
<h2>{html.escape(filepath.name)}</h2>
{body}
</body>
</html>"""

            return HTMLResponse(content=page)

        except Exception as error:
            raise HTTPException(
                status_code=500,
                detail=f"Could not preview Word document: {error}"
            )

    media_type = mimetypes.guess_type(filepath.name)[0] or "application/octet-stream"

    return FileResponse(
        filepath,
        media_type=media_type,
        filename=filepath.name,
        content_disposition_type="inline"
    )


# ==================================================
# RETRIEVAL
# ==================================================


def retrieve_study_material(
    query: str,
    subject: Optional[str],
    marks: int,
    document: Optional[str] = None
):
    """Hybrid semantic and lexical retrieval with strict filters."""

    from difflib import SequenceMatcher

    model, db, engine_seconds = get_engine()

    total = db.count()
    if total == 0:
        return [], [], {
            "engine": engine_seconds,
            "embedding": 0,
            "retrieval": 0,
        }

    query_embedding, embedding_seconds = generate_embedding(model, query)

    filters = []

    if subject and subject.strip().lower() != "all":
        filters.append({"subject": subject.strip()})

    if document:
        filters.append({"relative_path": document})

    if len(filters) == 2:
        where_filter = {"$and": filters}
    elif len(filters) == 1:
        where_filter = filters[0]
    else:
        where_filter = None

    config = MARKS_CONFIG.get(marks, MARKS_CONFIG[5])

    available_chunks = (
        len(db.get(where=where_filter, include=[])["ids"])
        if where_filter else total
    )

    if available_chunks == 0:
        return [], [], {
            "engine": engine_seconds,
            "embedding": embedding_seconds,
            "retrieval": 0,
        }

    stop_words = {
        "the", "and", "for", "with", "from", "this", "that",
        "what", "when", "where", "which", "who", "why", "how",
        "find", "using", "use", "explain", "describe", "write", "does", "work", "system", "systems", "function", "functions", "human",
        "give", "show", "about", "into", "are", "was", "were",
        "is", "be", "to", "of", "in", "on", "an", "a", "as",
        "by", "or", "it", "its", "their", "your", "can",
        "please", "define", "discuss", "list", "state",
    }

    def tokenize(value):
        return [
            token.lower().strip("._+-")
            for token in re.findall(
                r"[a-zA-Z0-9][a-zA-Z0-9_+#.+-]*",
                value or ""
            )
            if token.strip("._+-")
        ]

    raw_terms = tokenize(query)
    query_terms = list(dict.fromkeys(
        term for term in raw_terms
        if len(term) >= 2 and term not in stop_words
    ))

    normalized_query = " ".join((query or "").lower().split())

    retrieval_started = time.perf_counter()

    candidate_count = min(
        max(config["chunks"] * 16, 48),
        80,
        available_chunks
    )

    results = db.query(
        query_embeddings=[query_embedding],
        n_results=candidate_count,
        where=where_filter,
        include=["documents", "metadatas", "distances"]
    )

    docs = results.get("documents", [[]])[0] or []
    metas = results.get("metadatas", [[]])[0] or []
    distances = results.get("distances", [[]])[0] or []

    candidates = []

    for semantic_rank, (chunk, metadata, distance) in enumerate(
        zip(docs, metas, distances), start=1
    ):
        metadata = metadata or {}

        # Absolute selected-document boundary.
        if document and metadata.get("relative_path") != document:
            continue

        # Defensive subject boundary.
        if (
            subject
            and subject.strip().lower() != "all"
            and metadata.get("subject") != subject.strip()
        ):
            continue

        lowered_chunk = (chunk or "").lower()
        doc_terms = set(tokenize(chunk))

        exact_matches = sum(
            1 for term in query_terms if term in doc_terms
        )

        coverage = (
            exact_matches / len(query_terms)
            if query_terms else 0.0
        )

        fuzzy_matches = 0

        for term in query_terms:
            if term in doc_terms or len(term) < 5:
                continue

            best_similarity = 0.0

            for word in doc_terms:
                if len(word) < 5:
                    continue

                similarity = SequenceMatcher(
                    None, term, word
                ).ratio()

                best_similarity = max(best_similarity, similarity)

            if best_similarity >= 0.86:
                fuzzy_matches += 1

        fuzzy_coverage = (
            fuzzy_matches / len(query_terms)
            if query_terms else 0.0
        )

        phrase_match = (
            1.0
            if normalized_query and normalized_query in lowered_chunk
            else 0.0
        )

        lexical_score = (
            0.70 * coverage
            + 0.15 * fuzzy_coverage
            + 0.15 * phrase_match
        )

        # Rank-based score avoids assumptions about distance units.
        semantic_score = 1.0 / (semantic_rank ** 0.5)

        combined_score = (
            0.58 * semantic_score
            + 0.42 * lexical_score
        )

        # Strict lexical relevance gate.
        # Semantic similarity ranks candidates only after topic matching.
        if not query_terms:
            continue

        if exact_matches == 0 and fuzzy_matches == 0:
            continue

        if coverage == 0 and fuzzy_coverage < 0.20:
            continue

        if exact_matches == 0 and fuzzy_coverage < 0.34:
            continue
        candidates.append({
            "score": combined_score,
            "semantic_rank": semantic_rank,
            "lexical_score": lexical_score,
            "chunk": chunk,
            "metadata": metadata,
        })

    candidates.sort(
        key=lambda item: (
            item["score"],
            item["lexical_score"],
            -item["semantic_rank"],
        ),
        reverse=True
    )

    selected = []
    seen_chunks = set()

    for item in candidates:
        normalized_chunk = " ".join(
            (item["chunk"] or "").lower().split()
        )

        if not normalized_chunk or normalized_chunk in seen_chunks:
            continue

        seen_chunks.add(normalized_chunk)
        selected.append(item)

        if len(selected) >= config["chunks"]:
            break

    chunks = [item["chunk"] for item in selected]
    metadata = [item["metadata"] for item in selected]

    retrieval_seconds = time.perf_counter() - retrieval_started

    return chunks, metadata, {
        "engine": engine_seconds,
        "embedding": embedding_seconds,
        "retrieval": retrieval_seconds,
    }


def build_sources_and_diagrams(chunks, metadata):
    sources = []
    diagrams = []
    seen_diagrams = set()
    context_parts = []

    for chunk, item in zip(chunks, metadata):
        item = item or {}

        source = item.get("source", "Study material")
        page = item.get("page", "Unknown")

        if source not in sources:
            sources.append(source)

        context_parts.append(
            f"[SOURCE: {source} | PAGE: {page}]\n{chunk}"
        )

        for diagram_id in item.get("diagram_ids", "").split(","):
            diagram_id = diagram_id.strip()

            if (
                diagram_id
                and diagram_id not in seen_diagrams
                and re.fullmatch(r"[a-f0-9]{32}", diagram_id)
            ):
                seen_diagrams.add(diagram_id)
                diagrams.append({
                    "id": diagram_id,
                    "page": page,
                    "source": source,
                    "url": f"/api/diagrams/{diagram_id}",
                })

    return "\n\n".join(context_parts), sources, diagrams[:4]


# ==================================================
# SHARED CHAT PROMPT
# ==================================================

ANSWER_INSTRUCTIONS = {
    2: (
        "Give a direct definition or answer and the two most important "
        "points. Keep it concise."
    ),
    5: (
        "Write a complete 5-mark exam answer. Include a short introduction, "
        "clearly explained key points and a brief conclusion when appropriate. "
        "Be concise but do not leave the answer unfinished."
    ),
    10: (
        "Write a detailed 10-mark exam answer with an introduction, headings, "
        "explanations, relevant steps or components, and a conclusion."
    ),
    15: (
        "Write a comprehensive 15-mark exam answer with an introduction, "
        "organised headings, detailed explanations, relevant classifications, "
        "steps and a conclusion."
    ),
}


def prepare_chat(request: ChatRequest):
    query = request.query.strip()

    if not query:
        raise ValueError("Please enter a question.")

    marks = request.marks or 5

    if marks not in MARKS_CONFIG:
        raise ValueError("Marks must be 2, 5, 10 or 15.")

    chunks, metadata, timings = retrieve_study_material(
        query,
        request.subject,
        marks,
        request.document
    )

    if not chunks:
        return {
            "messages": None,
            "sources": [],
            "diagrams": [],
            "timings": timings,
            "marks": marks,
        }

    context, sources, diagrams = build_sources_and_diagrams(
        chunks, metadata
    )

    system_prompt = f"""
You are Tiny LLM, a careful VTU engineering examination tutor.

Use ONLY the retrieved study material below.
Never invent definitions, facts, formulas, examples or steps.
Preserve technical terminology exactly as written in the source.
The retrieved text may come from OCR of scanned or handwritten notes.
If OCR text is garbled, incomplete, ambiguous or unreadable, do not guess what it was intended to say.
If the retrieved passages do not actually support the question, clearly say that the answer was not found in the selected material.
Do not combine unrelated topics or silently use another document.
If information is missing or uncertain, clearly explain the limitation.
Do not create fake diagrams or flowcharts. Original source images
are displayed separately by the application.

Target: {marks} marks.

ANSWER INSTRUCTIONS:
{ANSWER_INSTRUCTIONS[marks]}

Presentation:
- Use clear headings.
- Use numbered points where useful.
- Avoid repetition and filler.
- Make the answer easy to reproduce in an examination.
- Do not add unsupported external facts.

RETRIEVED MATERIAL:
{context}
"""

    return {
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": query},
        ],
        "sources": sources,
        "diagrams": diagrams,
        "timings": timings,
        "marks": marks,
    }


def no_material_answer():
    return (
        "I cannot find this in your indexed study materials. "
        "Please upload the relevant notes."
    )


# ==================================================
# NORMAL NON-STREAMING CHAT (PRESERVED)
# ==================================================

@app.post("/api/chat")
def chat(request: ChatRequest):
    total_started = time.perf_counter()

    try:
        prepared = prepare_chat(request)

        if prepared["messages"] is None:
            return {
                "status": "success",
                "answer": no_material_answer(),
                "sources": [],
                "diagrams": [],
                "performance": {},
            }

        ollama_started = time.perf_counter()

        response, _ = generate_answer(
            prepared["messages"],
            max_tokens=MARKS_CONFIG[prepared["marks"]]["tokens"]
        )

        ollama_seconds = time.perf_counter() - ollama_started
        answer = response["message"]["content"].strip()

        timings = prepared["timings"]
        report = build_performance_report(
            total_seconds=time.perf_counter() - total_started,
            engine_seconds=timings["engine"],
            embedding_seconds=timings["embedding"],
            retrieval_seconds=timings["retrieval"],
            ollama_seconds=ollama_seconds,
            response=response,
        )

        log_performance(report)

        return {
            "status": "success",
            "answer": answer,
            "sources": prepared["sources"],
            "diagrams": prepared["diagrams"],
            "performance": report,
        }

    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
    except Exception as error:
        logger.exception("Chat generation failed")
        raise HTTPException(
            status_code=500,
            detail=(
                f"AI assistant error: {error}. "
                "Check that Ollama is running and the model is installed."
            )
        )


# ==================================================
# STREAMING CHAT
# ==================================================

def ndjson_event(event_type, **payload):
    event = {"type": event_type, **payload}
    return json.dumps(event, ensure_ascii=False) + "\n"


@app.post("/api/chat/prepare")
def chat_prepare(request: ChatRequest):
    try:
        prepared = prepare_chat(request)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
    except Exception as error:
        logger.exception("Could not prepare Android chat")
        raise HTTPException(status_code=500, detail=str(error))

    return {
        "status": "success",
        "has_material": prepared["messages"] is not None,
        "messages": prepared["messages"],
        "sources": prepared["sources"],
        "diagrams": prepared["diagrams"],
        "timings": prepared["timings"],
        "marks": prepared["marks"],
        "fallback_answer": (
            no_material_answer()
            if prepared["messages"] is None
            else None
        ),
    }

@app.post("/api/chat/stream")
def chat_stream(request: ChatRequest):
    try:
        prepared = prepare_chat(request)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
    except Exception as error:
        logger.exception("Could not prepare streaming chat")
        raise HTTPException(status_code=500, detail=str(error))

    def generate():
        total_started = time.perf_counter()
        timings = prepared["timings"]

        if prepared["messages"] is None:
            yield ndjson_event(
                "start",
                sources=[],
                diagrams=[],
            )
            yield ndjson_event("token", content=no_material_answer())
            yield ndjson_event("done", performance={})
            return

        yield ndjson_event(
            "start",
            sources=prepared["sources"],
            diagrams=prepared["diagrams"],
        )

        options = {
            **OLLAMA_OPTIONS,
            "num_predict": MARKS_CONFIG[prepared["marks"]]["tokens"],
        }

        ollama_started = time.perf_counter()
        iterator = None
        final_response = None
        generation_started = None

        try:
            iterator = iter(ollama.chat(
                model=OLLAMA_MODEL,
                messages=prepared["messages"],
                stream=True,
                keep_alive=OLLAMA_KEEP_ALIVE,
                options=options,
            ))

            for chunk in iterator:
                message = (
                    chunk.get("message", {})
                    if isinstance(chunk, dict)
                    else getattr(chunk, "message", {})
                )

                content = (
                    message.get("content", "")
                    if isinstance(message, dict)
                    else getattr(message, "content", "")
                )

                if content:
                    if generation_started is None:
                        generation_started = time.perf_counter()

                    yield ndjson_event("token", content=content)

                done = (
                    chunk.get("done", False)
                    if isinstance(chunk, dict)
                    else getattr(chunk, "done", False)
                )

                if done:
                    final_response = chunk

            ollama_seconds = time.perf_counter() - ollama_started

            generation_seconds = (
                time.perf_counter() - generation_started
                if generation_started is not None
                else 0
            )

            report = build_performance_report(
                total_seconds=time.perf_counter() - total_started,
                engine_seconds=timings["engine"],
                embedding_seconds=timings["embedding"],
                retrieval_seconds=timings["retrieval"],
                ollama_seconds=ollama_seconds,
                response=final_response,
                generation_seconds=generation_seconds,
            )

            log_performance(report)

            yield ndjson_event(
                "done",
                sources=prepared["sources"],
                diagrams=prepared["diagrams"],
                performance=report,
            )

        except GeneratorExit:
            logger.info("Streaming client disconnected.")
            raise
        except Exception as error:
            logger.exception("Streaming generation failed")
            yield ndjson_event("error", message=str(error))
        finally:
            close_method = getattr(iterator, "close", None)
            if callable(close_method):
                try:
                    close_method()
                except Exception:
                    pass

    return StreamingResponse(
        generate(),
        media_type="application/x-ndjson",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


# ==================================================
# QUESTION PAPER GENERATOR (PRESERVED)
# ==================================================

@app.post("/api/question-paper")
def generate_question_paper(request: QuestionPaperRequest):
    if request.marks not in MARKS_CONFIG:
        raise HTTPException(
            status_code=400,
            detail="Marks must be 2, 5, 10 or 15."
        )

    if not 1 <= request.question_count <= 20:
        raise HTTPException(
            status_code=400,
            detail="Question count must be between 1 and 20."
        )

    started = time.perf_counter()

    try:
        model, db, engine_seconds = get_engine()
        total = db.count()

        if total == 0:
            return {
                "status": "success",
                "paper": "Your study library is empty. Upload notes first.",
                "sources": []
            }

        subject = (
            request.subject
            if request.subject and request.subject.lower() != "all"
            else None
        )
        module = (
            request.module.strip()
            if request.module and request.module.strip().lower() != "all"
            else None
        )

        where_filter = {"subject": subject} if subject else None

        available = (
            len(db.get(where=where_filter, include=[])["ids"])
            if where_filter else total
        )

        if available == 0:
            return {
                "status": "success",
                "paper": "No study materials were found for the selected subject.",
                "sources": []
            }

        search_query = (
            "Important examination topics, definitions, concepts, "
            "processes and answerable questions. "
            f"Subject: {subject or 'all subjects'}. "
            f"Module: {module or 'all modules'}. "
            "Find passages directly relevant to the requested module."
        )

        query_embedding, embedding_seconds = generate_embedding(
            model, search_query
        )

        retrieval_started = time.perf_counter()

        results = db.query(
            query_embeddings=[query_embedding],
            n_results=min(24, available),
            where=where_filter,
            include=["documents", "metadatas", "distances"]
        )

        docs = results.get("documents", [[]])[0] or []
        metas = results.get("metadatas", [[]])[0] or []
        distances = results.get("distances", [[]])[0] or []

        module_terms = set()
        if module:
            ignored = {
                "module", "unit", "chapter", "part", "the",
                "and", "for", "with", "from", "of", "in"
            }
            module_terms = {
                word.lower()
                for word in re.findall(r"[a-zA-Z0-9]+", module)
                if len(word) >= 2 and word.lower() not in ignored
            }

        normalized_module = (
            re.sub(r"[^a-z0-9]+", " ", module.lower()).strip()
            if module else ""
        )

        ranked = []

        for chunk, metadata, distance in zip(docs, metas, distances):
            metadata = metadata or {}

            text_lower = chunk.lower()
            normalized_text = re.sub(
                r"[^a-z0-9]+", " ", text_lower
            )

            exact_module = bool(
                normalized_module
                and normalized_module in normalized_text
            )

            words = set(re.findall(r"[a-zA-Z0-9]+", text_lower))
            module_score = (
                1.0 if exact_module else
                len(module_terms & words) / len(module_terms)
                if module_terms else 0.0
            )

            distance = float(distance) if distance is not None else 999.0
            semantic_score = 1.0 / (1.0 + max(0.0, distance))

            score = semantic_score + module_score * 1.5

            ranked.append((score, chunk, metadata, module_score))

        ranked.sort(key=lambda item: item[0], reverse=True)

        # Keep context compact while retaining enough evidence
        # for the requested number and depth of questions.
        selected_count = min(
            8,
            max(
                MARKS_CONFIG[request.marks]["chunks"],
                request.question_count
            )
        )
        selected = ranked[:selected_count]

        chunks = [item[1] for item in selected]
        metadata = [item[2] for item in selected]

        retrieval_seconds = time.perf_counter() - retrieval_started

        if not chunks:
            return {
                "status": "success",
                "paper": "I cannot find relevant content in the study materials.",
                "sources": []
            }

        context, sources, _ = build_sources_and_diagrams(
            chunks, metadata
        )

        answer_depth = {
            2: "Use a short definition and essential points.",
            5: "Give a concise introduction and explain the key points.",
            10: "Give a detailed explanation with headings and relevant steps.",
            15: "Give a comprehensive, organised answer with detailed explanations."
        }[request.marks]

        prompt = f"""
Create a VTU engineering model question paper using ONLY the
provided study material.

Subject: {subject or 'Not specified'}
Requested module: {module or 'All available modules'}
Marks per question: {request.marks}
Number of questions: {request.question_count}

REQUIREMENTS:
1. Generate exactly {request.question_count} distinct questions.
2. Every question must carry exactly {request.marks} marks.
3. Give a complete answer immediately after each question.
4. {answer_depth}
5. Use only facts supported by the supplied notes.
6. Do not repeat questions or invent unsupported topics.
7. Focus on the requested module. Do not mix unrelated modules.
8. If the notes do not support enough questions, clearly disclose this.

FORMAT:

VTU MODEL QUESTION PAPER

Subject: {subject or 'Not specified'}
Module: {module or 'All available modules'}

Q1. [Question] ({request.marks} Marks)

Answer:
[Complete answer based on the notes]

Continue until exactly {request.question_count} questions have
been generated.

STUDY MATERIAL:
{context}
"""

        # Compact output budgets for faster CPU generation.
        # Validate answer completeness with real test papers.
        per_question_tokens = {
            2: 90,
            5: 180,
            10: 320,
            15: 450
        }[request.marks]

        token_limit = min(
            3000,
            request.question_count * per_question_tokens
        )

        generation_started = time.perf_counter()

        response, generation_seconds = generate_answer(
            [
                {
                    "role": "system",
                    "content": (
                        "You are a careful VTU examination paper generator. "
                        "Generate the requested number of questions and "
                        "complete answers. Use only supplied evidence. "
                        "Follow the requested module and marks strictly."
                    )
                },
                {"role": "user", "content": prompt}
            ],
            max_tokens=token_limit
        )

        generation_seconds = time.perf_counter() - generation_started
        paper = response["message"]["content"].strip()

        # Ollama reports durations in nanoseconds.
        prompt_tokens = get_metric(response, "prompt_eval_count")
        prompt_duration = get_metric(response, "prompt_eval_duration") / 1e9
        generated_tokens = get_metric(response, "eval_count")
        generation_duration = get_metric(response, "eval_duration") / 1e9
        total_duration = get_metric(response, "total_duration") / 1e9
        model_load_duration = get_metric(response, "load_duration") / 1e9

        tokens_per_second = (
            generated_tokens / generation_duration
            if generation_duration > 0 else 0
        )

        logger.info(
            "Ollama generation detail | prompt_tokens=%d | "
            "prompt_eval=%.2fs | generated_tokens=%d | "
            "generation=%.2fs | tokens_per_second=%.2f | "
            "model_load=%.2fs | ollama_total=%.2fs",
            prompt_tokens,
            prompt_duration,
            generated_tokens,
            generation_duration,
            tokens_per_second,
            model_load_duration,
            total_duration
        )

        logger.info(
            "Question paper timings | engine=%.2fs | embedding=%.3fs | "
            "retrieval=%.3fs | generation=%.2fs | total=%.2fs | "
            "questions=%d | marks=%d | candidates=%d | selected=%d",
            engine_seconds,
            embedding_seconds,
            retrieval_seconds,
            generation_seconds,
            time.perf_counter() - started,
            request.question_count,
            request.marks,
            len(docs),
            len(chunks)
        )

        return {
            "status": "success",
            "paper": paper,
            "sources": sources
        }

    except HTTPException:
        raise
    except Exception as error:
        logger.exception("Question paper generation failed")
        raise HTTPException(
            status_code=500,
            detail=f"Question paper generation failed: {error}"
        )



