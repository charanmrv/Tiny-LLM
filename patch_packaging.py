from pathlib import Path

main = Path("backend/main.py")
code = main.read_text(encoding="utf-8")

old = """BASE_DIR = Path(__file__).resolve().parent.parent
TINYLLM_DIR = BASE_DIR / "tinyllm"
SYLLABUS_DIR = TINYLLM_DIR / "syllabus"
VECTOR_DB_DIR = TINYLLM_DIR / "vector_db" / "chroma"
"""

new = """BASE_DIR = Path(__file__).resolve().parent.parent
TINYLLM_DIR = (
    Path(os.environ["TINYLLM_DATA_DIR"]) / "tinyllm"
    if os.environ.get("TINYLLM_DATA_DIR")
    else BASE_DIR / "tinyllm"
)
SYLLABUS_DIR = TINYLLM_DIR / "syllabus"
VECTOR_DB_DIR = TINYLLM_DIR / "vector_db" / "chroma"
EMBEDDING_MODEL_DIR = TINYLLM_DIR / "models" / "embedding"
"""

if old not in code:
    raise SystemExit("Could not safely locate main.py storage configuration.")

code = code.replace(old, new, 1)

old_model = 'embedding_model = SentenceTransformer("all-MiniLM-L6-v2")'
new_model = '''embedding_source = (
            str(EMBEDDING_MODEL_DIR)
            if (EMBEDDING_MODEL_DIR / "config.json").exists()
            else "all-MiniLM-L6-v2"
        )
        embedding_model = SentenceTransformer(embedding_source)'''

if old_model not in code:
    raise SystemExit("Could not safely locate embedding model initialization.")

code = code.replace(old_model, new_model, 1)
main.write_text(code, encoding="utf-8")

ocr = Path("backend/ocr_diagrams.py")
code = ocr.read_text(encoding="utf-8")

old = """BASE_DIR = Path(__file__).resolve().parent.parent
TINYLLM_DIR = BASE_DIR / "tinyllm"
"""

new = """BASE_DIR = Path(__file__).resolve().parent.parent
TINYLLM_DIR = (
    Path(__import__("os").environ["TINYLLM_DATA_DIR"]) / "tinyllm"
    if __import__("os").environ.get("TINYLLM_DATA_DIR")
    else BASE_DIR / "tinyllm"
)
"""

if old not in code:
    raise SystemExit("Could not safely locate OCR storage configuration.")

code = code.replace(old, new, 1)
ocr.write_text(code, encoding="utf-8")

print("Backend storage paths updated.")
