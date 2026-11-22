
import io
import uuid
from difflib import SequenceMatcher
from pathlib import Path

import easyocr
import pymupdf as fitz
import numpy as np
from PIL import Image, ImageEnhance, ImageFilter, ImageOps


# --------------------------------------------------
# PATHS AND CONFIGURATION
# --------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent.parent
TINYLLM_DIR = (
    Path(__import__("os").environ["TINYLLM_DATA_DIR"]) / "tinyllm"
    if __import__("os").environ.get("TINYLLM_DATA_DIR")
    else BASE_DIR / "tinyllm"
)

ASSETS_DIR = TINYLLM_DIR / "assets" / "diagrams"
MODEL_DIR = TINYLLM_DIR / "models" / "easyocr"

ASSETS_DIR.mkdir(parents=True, exist_ok=True)
MODEL_DIR.mkdir(parents=True, exist_ok=True)

_reader = None

SUPPORTED_IMAGE_FORMATS = {
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".tif",
    ".tiff",
}

# --------------------------------------------------
# OCR ENGINE
# --------------------------------------------------

def get_reader():
    """Load EasyOCR once and reuse it."""

    global _reader

    if _reader is None:
        _reader = easyocr.Reader(
            ["en"],
            gpu=False,
            model_storage_directory=str(MODEL_DIR),
            download_enabled=False,
        )

    return _reader


# --------------------------------------------------
# IMAGE PREPROCESSING
# --------------------------------------------------

def preprocess_image(image):
    """
    Improve image readability before OCR.

    Operations:
    - Convert to RGB
    - Correct image orientation where possible
    - Improve contrast
    - Sharpen text
    - Enlarge small images
    """

    image = ImageOps.exif_transpose(image)
    image = image.convert("RGB")

    width, height = image.size

    # Enlarge small images to improve OCR recognition.
    if max(width, height) < 1800:
        scale = min(2.0, 1800 / max(width, height))
        image = image.resize(
            (
                int(width * scale),
                int(height * scale),
            ),
            Image.Resampling.LANCZOS,
        )

    # Improve contrast and sharpness.
    grayscale = ImageOps.grayscale(image)
    grayscale = ImageOps.autocontrast(grayscale, cutoff=1)

    grayscale = ImageEnhance.Contrast(
        grayscale
    ).enhance(1.5)

    grayscale = grayscale.filter(
        ImageFilter.UnsharpMask(
            radius=2,
            percent=150,
            threshold=3,
        )
    )

    return grayscale.convert("RGB")


# --------------------------------------------------
# OCR RECOGNITION
# --------------------------------------------------

def recognize_image(image):
    """
    Recognize text conservatively.
    Reject OCR output when preprocessing variants strongly disagree.
    """
    reader = get_reader()

    try:
        import cv2

        processed = preprocess_image(image)
        rgb = np.array(processed)
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)

        variants = [rgb]

        clahe = cv2.createCLAHE(
            clipLimit=2.0,
            tileGridSize=(8, 8)
        )
        enhanced = clahe.apply(gray)
        variants.append(cv2.cvtColor(enhanced, cv2.COLOR_GRAY2RGB))

        adaptive = cv2.adaptiveThreshold(
            enhanced,
            255,
            cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY,
            31,
            11
        )
        variants.append(cv2.cvtColor(adaptive, cv2.COLOR_GRAY2RGB))

        candidates = []

        for variant in variants:
            results = reader.readtext(
                variant,
                detail=1,
                paragraph=False,
                batch_size=1
            )

            lines = []
            confidences = []

            for result in results:
                if len(result) < 3:
                    continue

                box, detected_text, confidence = result
                detected_text = str(detected_text).strip()
                confidence = float(confidence)

                if not detected_text or confidence < 0.10:
                    continue

                try:
                    center_y = sum(point[1] for point in box) / 4
                    center_x = sum(point[0] for point in box) / 4
                except Exception:
                    center_y, center_x = len(lines), 0

                lines.append((center_y, center_x, detected_text))
                confidences.append(confidence)

            lines.sort(key=lambda item: (item[0], item[1]))
            text = "\n".join(item[2] for item in lines)

            if text.strip():
                average_confidence = sum(confidences) / len(confidences)
                word_count = len(text.split())
                score = average_confidence * (
                    0.75 + 0.25 * min(word_count / 12, 1)
                )
                candidates.append({
                    "score": score,
                    "confidence": average_confidence,
                    "text": text,
                })

        if not candidates:
            print("OCR rejected: no readable text regions detected.")
            return ""

        candidates.sort(key=lambda item: item["score"], reverse=True)
        best = candidates[0]
        word_count = len(best["text"].split())

        if best["confidence"] < 0.25:
            print(
                "OCR rejected: low confidence "
                f"({best['confidence']:.3f})."
            )
            return ""

        if len(candidates) >= 2:
            normalized = [
                "".join(ch.lower() for ch in item["text"] if ch.isalnum())
                for item in candidates
            ]
            agreements = [
                SequenceMatcher(None, normalized[i], normalized[j]).ratio()
                for i in range(len(normalized))
                for j in range(i + 1, len(normalized))
                if normalized[i] and normalized[j]
            ]
            agreement = max(agreements, default=0.0)

            if agreement < 0.18:
                print(
                    "OCR rejected: preprocessing variants disagree "
                    f"(best agreement {agreement:.3f})."
                )
                return ""

        elif best["confidence"] < 0.65 or word_count < 8:
            print("OCR rejected: only one weak OCR result was available.")
            return ""

        print(
            "OCR accepted: "
            f"confidence={best['confidence']:.3f}, "
            f"words={word_count}."
        )
        return best["text"]

    except Exception as error:
        print(f"OCR recognition warning: {error}")
        return ""


# SAVE DIAGRAMS AND IMAGES
# --------------------------------------------------

def save_diagram(image, page_number=None):
    """Save an image in the existing diagrams directory."""

    diagram_id = uuid.uuid4().hex
    filename = f"{diagram_id}.png"
    filepath = ASSETS_DIR / filename

    image = ImageOps.exif_transpose(image)
    image = image.convert("RGB")

    image.save(
        filepath,
        format="PNG",
        optimize=True,
    )

    return {
        "id": diagram_id,
        "page": page_number,
        "filename": filename,
    }


# --------------------------------------------------
# PDF IMAGE EXTRACTION
# --------------------------------------------------

def extract_pdf_images(document, page, page_number):
    """
    Extract embedded images from a PDF page.

    Returns:
        diagrams: list of saved diagram metadata
        extracted_text: OCR text found inside embedded images
    """

    diagrams = []
    extracted_text = []
    seen_xrefs = set()

    for image_info in page.get_images(full=True):
        xref = image_info[0]

        if xref in seen_xrefs:
            continue

        seen_xrefs.add(xref)

        try:
            image_data = document.extract_image(xref)

            image_bytes = image_data.get("image")

            if not image_bytes:
                continue

            image = Image.open(
                io.BytesIO(image_bytes)
            ).convert("RGB")

            width, height = image.size

            # Ignore tiny decorative images and logos.
            if width < 100 or height < 80:
                continue

            diagram = save_diagram(
                image,
                page_number,
            )

            diagrams.append(diagram)

            # Also read text contained inside the image.
            image_text = recognize_image(image)

            if image_text.strip():
                extracted_text.append(
                    f"[Text extracted from image on page {page_number}]\n"
                    f"{image_text}"
                )

        except Exception as error:
            print(
                f"PDF image extraction warning "
                f"(page {page_number}): {error}"
            )

    return diagrams, extracted_text


# --------------------------------------------------
# PDF PAGE PROCESSING
# --------------------------------------------------

def process_pdf(filepath):
    """Extract text, OCR scanned pages, and preserve diagrams."""

    pages = []

    document = fitz.open(filepath)

    try:
        for page_index, page in enumerate(document):
            page_number = page_index + 1

            print(
                f"Processing PDF page {page_number}/{len(document)}"
            )

            # First extract selectable PDF text.
            text = page.get_text("text").strip()

            diagrams = []
            additional_image_text = []

            # Extract actual embedded images.
            image_diagrams, image_text = extract_pdf_images(
                document,
                page,
                page_number,
            )

            diagrams.extend(image_diagrams)
            additional_image_text.extend(image_text)

            # Detect vector illustrations and drawings.
            try:
                drawings = page.get_drawings()
                has_drawings = len(drawings) > 5
            except Exception:
                has_drawings = False

            # Determine whether the page needs full-page OCR.
            word_count = len(text.split())

            needs_ocr = (
                len(text) < 250
                or word_count < 35
            )

            if needs_ocr or has_drawings:
                # Render page at higher resolution.
                pixmap = page.get_pixmap(
                    matrix=fitz.Matrix(2.0, 2.0),
                    alpha=False,
                )

                page_image = Image.frombytes(
                    "RGB",
                    [pixmap.width, pixmap.height],
                    pixmap.samples,
                )

                # Save the page image when it contains vector
                # drawings or when it is a scanned page.
                if has_drawings or (
                    needs_ocr and not diagrams
                ):
                    diagram = save_diagram(
                        page_image,
                        page_number,
                    )

                    diagrams.append(diagram)

                # OCR the complete page if selectable text is
                # missing or insufficient.
                if needs_ocr:
                    page_ocr = recognize_image(page_image)

                    if page_ocr.strip():
                        if text:
                            text += "\n\n"

                        text += page_ocr

            if additional_image_text:
                text += "\n\n"
                text += "\n\n".join(additional_image_text)

            pages.append({
                "page": page_number,
                "text": text.strip(),
                "diagrams": diagrams,
            })

    finally:
        document.close()

    return pages


# --------------------------------------------------
# IMAGE DOCUMENT PROCESSING
# --------------------------------------------------

def process_image_document(filepath):
    """Process scanned notes and standalone images."""

    image = Image.open(filepath).convert("RGB")

    diagram = save_diagram(image, 1)

    text = recognize_image(image)

    return [{
        "page": 1,
        "text": text,
        "diagrams": [diagram],
    }]


# --------------------------------------------------
# DOCX PROCESSING
# --------------------------------------------------

def process_docx(filepath):
    """Extract text from Word documents."""

    from docx import Document

    document = Document(filepath)

    text = "\n".join(
        paragraph.text
        for paragraph in document.paragraphs
        if paragraph.text.strip()
    )

    return [{
        "page": 1,
        "text": text,
        "diagrams": [],
    }]


# --------------------------------------------------
# TXT PROCESSING
# --------------------------------------------------

def process_txt(filepath):
    """Read plain text documents."""

    text = filepath.read_text(
        encoding="utf-8",
        errors="ignore",
    )

    return [{
        "page": 1,
        "text": text,
        "diagrams": [],
    }]


# --------------------------------------------------
# MAIN DOCUMENT PROCESSOR
# --------------------------------------------------

def process_document(filepath):
    """
    Main entry point used by backend/main.py.

    Supported formats:
    - PDF
    - PNG
    - JPG / JPEG
    - WEBP
    - TIFF
    - DOCX
    - TXT

    Return format remains compatible with the existing
    Tiny LLM document indexing system.
    """

    filepath = Path(filepath)

    if not filepath.exists():
        raise FileNotFoundError(
            f"Document not found: {filepath}"
        )

    extension = filepath.suffix.lower()

    print(f"Starting document processing: {filepath.name}")

    if extension == ".pdf":
        pages = process_pdf(filepath)

    elif extension in SUPPORTED_IMAGE_FORMATS:
        pages = process_image_document(filepath)

    elif extension == ".docx":
        pages = process_docx(filepath)

    elif extension == ".txt":
        pages = process_txt(filepath)

    else:
        raise ValueError(
            f"Unsupported document format: {extension}"
        )

    print(
        f"Document processing completed: "
        f"{filepath.name} | Pages: {len(pages)}"
    )

    return pages
