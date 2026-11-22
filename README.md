# 🎓 Tiny LLM -Academic RAG System

A 100% offline, privacy-focused, zero-cost Retrieval-Augmented Generation (RAG) web application tailored for VTU engineering students.

## 🌟 Key Features
- **Zero API Cost**: Runs entirely on local hardware (No OpenAI/Anthropic keys required).
- **Auto-Bootstrapping**: Automatically creates the necessary folder hierarchy on launch.
- **Local LLM**: Powered by Ollama running the `llama3.2` model.
- **Smart Metadata**: Automatically tags documents by Year, Semester, and Subject based on folder structure.
- **Multi-Format Support**: Ingests `.pdf`, `.docx`, and `.txt` files recursively.

## 🛠️ Technical Stack
- **Frontend**: Streamlit
- **LLM Engine**: Ollama (`llama3.2`)
- **Vector DB**: ChromaDB
- **Embeddings**: `sentence-transformers/pytorch`
- **Extractors**: PyMuPDF (`fitz`), `python-docx`
# Tiny LLM — Offline Academic Study Assistant

**Version:** 3.0.0

Tiny LLM is a privacy-focused academic study application that helps students learn from their own study materials using locally running AI.

## Features

- Local AI assistant powered by Ollama and Llama 3.2.
- Retrieval-Augmented Generation (RAG) using ChromaDB.
- Intelligent search across all study documents.
- Strict document-specific retrieval.
- Streaming AI responses.
- Study Library with filters and individual document viewing.
- PDF, DOCX, TXT and image-based document support.
- OCR for scanned documents and handwritten notes, with conservative rejection of uncertain text.
- Flashcards and study planner.
- Progress tracking.
- Question paper generation.
- Diagrams and study visualizations.
- Bright academic interface with dark mode.
- Local data storage.

## Technology Stack

| Component | Technology |
|---|---|
| Frontend | React, TypeScript, Vite |
| Desktop | Electron |
| Backend | Python, FastAPI |
| AI | Ollama, Llama 3.2 |
| Vector database | ChromaDB |
| Embeddings | Sentence Transformers |
| OCR | EasyOCR |
| Document processing | PyMuPDF, python-docx |

## Project Structure

```text
Tiny_LLM/
├── backend/
│   ├── main.py
│   ├── launcher.py
│   ├── ocr_diagrams.py
│   └── requirements.txt
├── frontend/
│   └── frontend/
│       ├── src/
│       ├── electron.cjs
│       └── package.json
├── packaging/
│   └── initial-data/
├── tinyllm/
│   ├── syllabus/
│   ├── vector_db/
│   └── models/
└── README.md
```

## Windows Installation

1. Install Ollama from https://ollama.com/.
2. Download the model:

   ```bash
   ollama pull llama3.2
   ```

3. Ensure Ollama is running.
4. Run `Tiny LLM Setup 3.0.0.exe`.
5. Launch Tiny LLM from the desktop shortcut or Start menu.

The Windows installer is located at:

`frontend/frontend/release/Tiny LLM Setup 3.0.0.exe`

**Important:** Ollama and Llama 3.2 are separate prerequisites and are not bundled in the installer.

## Development Setup

### Backend

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python launcher.py
```

### Frontend

Open another terminal:

```powershell
cd frontend/frontend
npm install
npm run dev
```

### Windows desktop build

```powershell
cd frontend/frontend
npm run app:build
```

## Adding Study Materials

Place study materials inside:

`tinyllm/syllabus/`

Organize them by year, semester and subject.

Example:

```text
syllabus/
└── Year_3/
    └── Sem_5/
        └── Computer_Science/
            ├── notes.pdf
            └── programming.docx
```

Use the application's Library and indexing workflow when adding or updating documents.

## Cross-Platform Compatibility

### Windows
Windows desktop installer built using Electron and NSIS.

### macOS
A macOS desktop release requires a macOS build environment, a compatible packaged backend and platform testing. DMG generation is pending.

### Android
Android requires a dedicated mobile packaging strategy and compatible local AI runtime. The React interface can be adapted for mobile, but the Electron desktop installer cannot run on Android. APK generation and device testing are pending.

These platforms must be tested before being declared fully supported.

## Privacy

Tiny LLM is designed to process study documents, prompts and AI responses locally. Internet access may be required to install dependencies and download models. Offline operation depends on those components already being available on the device.

## Build Status

- Windows installer: Built.
- Packaged backend health: Passed.
- Database connectivity: Verified.
- macOS DMG: Pending.
- Android APK: Pending.
