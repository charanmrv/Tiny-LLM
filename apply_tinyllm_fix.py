from pathlib import Path
import re
import shutil
import sys

ROOT = Path.cwd()
BACKEND = ROOT / "backend" / "main.py"
APP = ROOT / "frontend" / "frontend" / "src" / "App.tsx"
CSS = ROOT / "frontend" / "frontend" / "src" / "App.css"

for path in (BACKEND, APP, CSS):
    if not path.is_file():
        sys.exit(f"STOP: File not found: {path}")

backend = BACKEND.read_text(encoding="utf-8")
app = APP.read_text(encoding="utf-8")
css = CSS.read_text(encoding="utf-8")

def replace_once(content, old, new, label):
    count = content.count(old)
    if count < 1:
        raise RuntimeError(
            f"{label}: no matching section found. "
            "No files have been changed."
        )
    return content.replace(old, new)

def replace_regex_once(content, pattern, replacement, label):
    updated, count = re.subn(pattern, replacement, content, count=1, flags=re.S)
    if count != 1:
        raise RuntimeError(
            f"{label}: expected one matching section, found {count}. "
            "No files have been changed."
        )
    return updated

# --------------------------------------------------
# BACKEND: imports
# --------------------------------------------------

if "import html\n" not in backend:
    backend = replace_once(
        backend,
        "import json\n",
        "import json\nimport html\nimport mimetypes\n",
        "Backend imports"
    )

backend = replace_once(
    backend,
    "from fastapi.responses import FileResponse, StreamingResponse",
    "from fastapi.responses import FileResponse, StreamingResponse, HTMLResponse",
    "Backend response imports"
)

# --------------------------------------------------
# BACKEND: request model
# --------------------------------------------------

backend = replace_once(
    backend,
    "class ChatRequest(BaseModel):\n"
    "    query: str\n"
    "    subject: Optional[str] = None\n"
    "    marks: Optional[int] = 5",
    "class ChatRequest(BaseModel):\n"
    "    query: str\n"
    "    subject: Optional[str] = None\n"
    "    document: Optional[str] = None\n"
    "    marks: Optional[int] = 5",
    "ChatRequest model"
)

# --------------------------------------------------
# BACKEND: include relative path in library response
# --------------------------------------------------

backend = replace_once(
    backend,
    '            documents[relative_path] = {\n'
    '                "filename": metadata.get("source", ""),\n'
    '                "year": metadata.get("year", ""),\n'
    '                "semester": metadata.get("semester", ""),\n'
    '                "subject": metadata.get("subject", ""),\n'
    '            }',
    '            documents[relative_path] = {\n'
    '                "filename": metadata.get("source", ""),\n'
    '                "year": metadata.get("year", ""),\n'
    '                "semester": metadata.get("semester", ""),\n'
    '                "subject": metadata.get("subject", ""),\n'
    '                "relative_path": relative_path,\n'
    '            }',
    "Library document metadata"
)

# --------------------------------------------------
# BACKEND: original document preview route
# --------------------------------------------------

view_route = r'''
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


'''

backend = replace_once(
    backend,
    "# ==================================================\n# RETRIEVAL\n# ==================================================",
    view_route + "# ==================================================\n# RETRIEVAL\n# ==================================================",
    "Document preview endpoint insertion"
)

# --------------------------------------------------
# BACKEND: document-aware retrieval
# --------------------------------------------------

retrieval_function = r'''def retrieve_study_material(
    query: str,
    subject: Optional[str],
    marks: int,
    document: Optional[str] = None
):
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

    if subject and subject.lower() != "all":
        filters.append({"subject": subject})

    if document:
        # The document path uniquely identifies one uploaded file.
        filters.append({"relative_path": document})

    if len(filters) == 2:
        where_filter = {"$and": filters}
    elif len(filters) == 1:
        where_filter = filters[0]
    else:
        where_filter = None

    config = MARKS_CONFIG.get(marks, MARKS_CONFIG[5])

    # Count only the selected subject/document before querying.
    available_chunks = db.count(where=where_filter) if where_filter else total

    if available_chunks == 0:
        return [], [], {
            "engine": engine_seconds,
            "embedding": embedding_seconds,
            "retrieval": 0,
        }

    retrieval_started = time.perf_counter()

    results = db.query(
        query_embeddings=[query_embedding],
        n_results=min(config["chunks"], available_chunks),
        where=where_filter,
        include=["documents", "metadatas", "distances"]
    )

    retrieval_seconds = time.perf_counter() - retrieval_started

    chunks = (
        results["documents"][0]
        if results.get("documents") and results["documents"][0]
        else []
    )

    metadata = (
        results["metadatas"][0]
        if results.get("metadatas") and results["metadatas"][0]
        else []
    )

    return chunks, metadata, {
        "engine": engine_seconds,
        "embedding": embedding_seconds,
        "retrieval": retrieval_seconds,
    }


'''

backend = replace_regex_once(
    backend,
    r"def retrieve_study_material\(.*?(?=\ndef build_sources_and_diagrams\()",
    retrieval_function,
    "Document-aware retrieval function"
)

# --------------------------------------------------
# BACKEND: pass selected document into retrieval
# --------------------------------------------------

backend = replace_once(
    backend,
    "    chunks, metadata, timings = retrieve_study_material(\n"
    "        query,\n"
    "        request.subject,\n"
    "        marks\n"
    "    )",
    "    chunks, metadata, timings = retrieve_study_material(\n"
    "        query,\n"
    "        request.subject,\n"
    "        marks,\n"
    "        request.document\n"
    "    )",
    "Chat retrieval call"
)

# --------------------------------------------------
# BACKEND: stricter OCR and evidence instructions
# --------------------------------------------------

backend = replace_once(
    backend,
    "Use ONLY the retrieved study material below.\n"
    "Never invent definitions, facts, formulas, examples or steps.\n"
    "Preserve technical terminology.\n"
    "If information is missing, clearly say so.",
    "Use ONLY the retrieved study material below.\n"
    "Never invent definitions, facts, formulas, examples or steps.\n"
    "Preserve technical terminology exactly as written in the source.\n"
    "The retrieved text may come from OCR of scanned or handwritten notes.\n"
    "If OCR text is garbled, incomplete, ambiguous or unreadable, do not guess what it was intended to say.\n"
    "If the retrieved passages do not actually support the question, clearly say that the answer was not found in the selected material.\n"
    "Do not combine unrelated topics or silently use another document.\n"
    "If information is missing or uncertain, clearly explain the limitation.",
    "Evidence and OCR instructions"
)

# --------------------------------------------------
# FRONTEND: document type
# --------------------------------------------------

app = replace_once(
    app,
    "type FileItem = {\n"
    "  year: string\n"
    "  semester: string\n"
    "  subject: string\n"
    "  source: string\n"
    "}",
    "type FileItem = {\n"
    "  year: string\n"
    "  semester: string\n"
    "  subject: string\n"
    "  source: string\n"
    "  relative_path: string\n"
    "}",
    "Frontend FileItem type"
)

# --------------------------------------------------
# FRONTEND: state for selected document and preview
# --------------------------------------------------

state_pattern = r"(  const \[subject, setSubject\] = useState\('All'\)\n)"
state_match = re.search(state_pattern, app)

if not state_match:
    raise RuntimeError(
        "Could not find the Assistant subject state. No files have been changed."
    )

state_addition = (
    "  const [selectedDocument, setSelectedDocument] = useState('All')\n"
    "  const [viewingFile, setViewingFile] = useState<FileItem | null>(null)\n"
)

app = app[:state_match.end()] + state_addition + app[state_match.end():]

# --------------------------------------------------
# FRONTEND: retain relative path from API
# --------------------------------------------------

app = replace_once(
    app,
    "        subject: item.subject || 'Uncategorised',\n"
    "        source: item.source || item.filename || item.name || 'Untitled document'\n"
    "      }))",
    "        subject: item.subject || 'Uncategorised',\n"
    "        source: item.source || item.filename || item.name || 'Untitled document',\n"
    "        relative_path: item.relative_path || ''\n"
    "      }))",
    "Library API mapping"
)

# --------------------------------------------------
# FRONTEND: document choices for Assistant
# --------------------------------------------------

app = replace_once(
    app,
    "  const subjectOptions = ['All', ...stats.subjects]\n",
    "  const subjectOptions = ['All', ...stats.subjects]\n"
    "  const assistantDocuments = files.filter(file =>\n"
    "    file.relative_path && (subject === 'All' || file.subject === subject)\n"
    "  )\n",
    "Assistant document choices"
)

# --------------------------------------------------
# FRONTEND: include document in streaming request
# --------------------------------------------------

app = replace_once(
    app,
    "          subject: subject === 'All' ? null : subject,\n"
    "          marks",
    "          subject: subject === 'All' ? null : subject,\n"
    "          document: selectedDocument === 'All' ? null : selectedDocument,\n"
    "          marks",
    "Streaming chat request body"
)

# --------------------------------------------------
# FRONTEND: Assistant document dropdown
# --------------------------------------------------

app = replace_once(
    app,
    "                  <select value={subject} onChange={e => setSubject(e.target.value)}>\n"
    "                    {subjectOptions.map(item => <option key={item}>{item}</option>)}\n"
    "                  </select>\n\n"
    "                  <label>ANSWER LENGTH</label>",
    "                  <select value={subject} onChange={e => {\n"
    "                    setSubject(e.target.value)\n"
    "                    setSelectedDocument('All')\n"
    "                  }}>\n"
    "                    {subjectOptions.map(item => <option key={item}>{item}</option>)}\n"
    "                  </select>\n\n"
    "                  <label>DOCUMENT FILTER</label>\n"
    "                  <select\n"
    "                    value={selectedDocument}\n"
    "                    onChange={e => setSelectedDocument(e.target.value)}\n"
    "                  >\n"
    "                    <option value=\"All\">All documents in selected subject</option>\n"
    "                    {assistantDocuments.map(file => (\n"
    "                      <option key={file.relative_path} value={file.relative_path}>\n"
    "                        {file.source}\n"
    "                      </option>\n"
    "                    ))}\n"
    "                  </select>\n\n"
    "                  <label>ANSWER LENGTH</label>",
    "Assistant document filter UI"
)

# --------------------------------------------------
# FRONTEND: Library table View action
# --------------------------------------------------

app = replace_once(
    app,
    "<tr><th>DOCUMENT</th><th>YEAR</th><th>SEMESTER</th><th>SUBJECT</th><th>STATUS</th></tr>",
    "<tr><th>DOCUMENT</th><th>YEAR</th><th>SEMESTER</th><th>SUBJECT</th><th>STATUS</th><th>ACTION</th></tr>",
    "Library table heading"
)

app = replace_once(
    app,
    "                          <td><span className=\"indexed\"><i /> Indexed</span></td>\n"
    "                        </tr>",
    "                          <td><span className=\"indexed\"><i /> Indexed</span></td>\n"
    "                          <td>\n"
    "                            <button\n"
    "                              type=\"button\"\n"
    "                              className=\"view-document-btn\"\n"
    "                              onClick={() => setViewingFile(file)}\n"
    "                              disabled={!file.relative_path}\n"
    "                            >\n"
    "                              <Eye size={14} /> View\n"
    "                            </button>\n"
    "                          </td>\n"
    "                        </tr>",
    "Library View button"
)

# --------------------------------------------------
# FRONTEND: preview modal
# --------------------------------------------------

preview_modal = r'''          {viewingFile && (
            <div
              className="document-viewer-backdrop"
              onClick={() => setViewingFile(null)}
            >
              <section
                className="document-viewer"
                role="dialog"
                aria-modal="true"
                aria-label={`Preview ${viewingFile.source}`}
                onClick={event => event.stopPropagation()}
              >
                <div className="document-viewer-header">
                  <div>
                    <b>{viewingFile.source}</b>
                    <small>
                      {viewingFile.subject.replaceAll('_', ' ')} · Original uploaded document
                    </small>
                  </div>
                  <button
                    type="button"
                    className="icon-btn"
                    aria-label="Close document preview"
                    onClick={() => setViewingFile(null)}
                  >
                    <X size={19} />
                  </button>
                </div>
                <iframe
                  title={`Preview of ${viewingFile.source}`}
                  src={`${API}/api/library/view/${viewingFile.relative_path.replaceAll('\\', '/').split('/').map(encodeURIComponent).join('/')}`}
                />
              </section>
            </div>
          )}

'''

app = replace_once(
    app,
    "          <footer>\n",
    preview_modal + "          <footer>\n",
    "Document preview modal"
)

# --------------------------------------------------
# FRONTEND CSS: preview and View button
# --------------------------------------------------

css += r'''

/* Library document preview */
.app .view-document-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 7px;
  padding: 8px 12px;
  border: 1px solid var(--border, #dce2ea);
  border-radius: 8px;
  background: transparent;
  color: var(--text, inherit);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  white-space: nowrap;
}

.app .view-document-btn:hover {
  border-color: var(--accent, #8b7cf6);
  color: var(--accent, #8b7cf6);
}

.app .document-viewer-backdrop {
  position: fixed;
  inset: 0;
  z-index: 9999;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px;
  background: rgba(10, 15, 25, .72);
  backdrop-filter: blur(5px);
}

.app .document-viewer {
  display: flex;
  flex-direction: column;
  width: min(1100px, 100%);
  height: min(850px, calc(100vh - 48px));
  overflow: hidden;
  border: 1px solid var(--border, #dce2ea);
  border-radius: 14px;
  background: var(--panel, #fff);
  box-shadow: 0 24px 80px rgba(0, 0, 0, .3);
}

.app .document-viewer-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 14px 18px;
  border-bottom: 1px solid var(--border, #dce2ea);
}

.app .document-viewer-header > div {
  display: flex;
  flex-direction: column;
  min-width: 0;
  gap: 4px;
}

.app .document-viewer-header b {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.app .document-viewer-header small {
  color: var(--muted, #788397);
  font-size: 11px;
}

.app .document-viewer iframe {
  flex: 1;
  width: 100%;
  min-height: 0;
  border: 0;
  background: #fff;
}

@media (max-width: 760px) {
  .app .document-viewer-backdrop {
    padding: 8px;
  }

  .app .document-viewer {
    height: calc(100vh - 16px);
    border-radius: 10px;
  }
}
'''

# --------------------------------------------------
# Write backups first, then all updated files
# --------------------------------------------------

from datetime import datetime

backup_dir = ROOT / "tinyllm_fix_backups" / datetime.now().strftime("%Y%m%d_%H%M%S")
backup_dir.mkdir(parents=True, exist_ok=True)

for path in (BACKEND, APP, CSS):
    shutil.copy2(path, backup_dir / path.name)

BACKEND.write_text(backend, encoding="utf-8")
APP.write_text(app, encoding="utf-8")
CSS.write_text(css, encoding="utf-8")

print("\nSUCCESS: Tiny LLM changes applied.")
print(f"Backups saved in: {backup_dir}")
print("\nUpdated:")
print("1. Backend document-specific retrieval")
print("2. OCR uncertainty and evidence instructions")
print("3. Library original-file preview endpoint")
print("4. Assistant document filter")
print("5. Library View button and preview window")
