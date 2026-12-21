"""Medical report text extraction and structured value parsing.

Engines, in order of preference:
1. PyMuPDF/pypdf for PDFs that contain a real text layer (most lab PDFs).
2. RapidOCR (PaddleOCR PP-OCR v4 models via ONNX Runtime) for images and scanned PDFs.
   This runs fully offline: the models ship inside the Python wheel, no network or key.
3. Tesseract via pytesseract when the binary is installed on the host.

Sarvam Vision is the intended managed OCR provider, but the account endpoint is not
provisioned in this deployment, so it is not called. Every response names the engine that
actually ran; PulseLine never labels RapidOCR output as Sarvam.

If no engine is available the API returns a clear 503 and the UI offers manual entry.
PulseLine never guesses a value it could not read.
"""
from __future__ import annotations

import importlib.util
import io
import re
import shutil
import threading
from dataclasses import dataclass

from app.config import get_settings
from app.core.errors import UpstreamUnavailable

settings = get_settings()

GLOSSARY = {
    "cbc": ("Complete Blood Count", "Measures red cells, white cells and platelets."),
    "hemoglobin": ("Haemoglobin", "The protein in red blood cells that carries oxygen."),
    "hba1c": ("HbA1c", "Average blood sugar over the past 2-3 months."),
    "esr": ("ESR", "A general marker of inflammation; not specific to any disease."),
    "crp": ("C-Reactive Protein", "A marker of inflammation produced by the liver."),
    "tsh": ("TSH", "A hormone that regulates the thyroid; used to screen thyroid function."),
    "creatinine": ("Creatinine", "A waste product filtered by the kidneys; used to check kidney function."),
    "sgpt": ("SGPT / ALT", "A liver enzyme; raised values need a doctor's interpretation."),
    "sgot": ("SGOT / AST", "A liver and muscle enzyme."),
    "ldl": ("LDL Cholesterol", "Often called 'bad' cholesterol; part of a lipid profile."),
    "hdl": ("HDL Cholesterol", "Often called 'good' cholesterol."),
    "platelet": ("Platelets", "Blood cells involved in clotting."),
    "wbc": ("White Blood Cells", "Immune cells; counts change with infection and other conditions."),
    "vitamin d": ("Vitamin D (25-OH)", "A vitamin involved in bone health."),
    "b12": ("Vitamin B12", "A vitamin involved in nerves and blood formation."),
    "d-dimer": ("D-Dimer", "A clot breakdown product; interpreted with the clinical picture."),
}

VALUE_LINE = re.compile(
    r"^\s*(?P<test>[A-Za-z][A-Za-z0-9 ()\-/.,&']{2,60}?)\s*[:=\-]?\s+"
    r"(?P<value><\s?|>\s?)?(?P<num>\d{1,4}(?:\.\d{1,3})?)\s*"
    r"(?P<unit>%|g/dL|gm/dl|mg/dL|mg/dl|mmol/L|µg/dL|ug/dL|mIU/L|IU/L|U/L|ng/mL|pg/mL|"
    r"cells/µL|cells/cumm|/µL|cumm|fL|pg|x10\^?\d+/[uµ]L|mL/min|mm/hr|mm/1hr|sec|"
    r"index|ratio|mEq/L|ng/L|pg/mL|U/mL|mU/L|% Hb|g/L)?\s*"
    r"(?:\(?\(?\s*(?P<low>\d{1,4}(?:\.\d{1,3})?)\s*[-–to]{1,3}\s*(?P<high>\d{1,4}(?:\.\d{1,3})?)\s*\)?\)?)?\s*$",
    re.IGNORECASE,
)


@dataclass
class ExtractedText:
    text: str
    engine: str
    confidence: float | None


def _pdf_text(data: bytes) -> str | None:
    try:
        import fitz  # PyMuPDF

        with fitz.open(stream=data, filetype="pdf") as doc:
            return "\n".join(page.get_text() for page in doc)
    except Exception:
        pass
    try:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        return "\n".join((page.extract_text() or "") for page in reader.pages)
    except Exception:
        return None


def _tesseract_text(data: bytes) -> str | None:
    try:
        import pytesseract
        from PIL import Image

        return pytesseract.image_to_string(Image.open(io.BytesIO(data)))
    except Exception:
        return None


# ---------------------------------------------------------------------------
# OCR engines
# ---------------------------------------------------------------------------

OCR_ENGINE = "rapidocr_onnx_ppocr_v4"
_ENGINE_LOCK = threading.Lock()
_ENGINE = None


def _available(module: str) -> bool:
    try:
        return importlib.util.find_spec(module) is not None
    except (ImportError, ValueError):
        return False


def _rapidocr():
    """Lazily build one RapidOCR engine. Model load is ~1s, so it is reused."""
    global _ENGINE
    if _ENGINE is not None:
        return _ENGINE
    if not _available("rapidocr_onnxruntime"):
        return None
    with _ENGINE_LOCK:
        if _ENGINE is None:
            try:
                from rapidocr_onnxruntime import RapidOCR

                _ENGINE = RapidOCR()
            except Exception:
                return None
    return _ENGINE


def _group_ocr_rows(result: list) -> list[str]:
    """RapidOCR returns one box per word fragment; rebuild reading-order lines.

    Boxes whose vertical centres are within ~60% of the box height belong to the
    same physical line. That turns "HbA1c" / "7.2" / "%" / "4.0 - 5.6" into one
    parseable row instead of four useless lines.
    """
    items = []
    for box, text, score in result or []:
        try:
            ys = [float(point[1]) for point in box]
            xs = [float(point[0]) for point in box]
        except Exception:
            continue
        if not text:
            continue
        items.append({
            "y": sum(ys) / len(ys),
            "x": sum(xs) / len(xs),
            "height": max(ys) - min(ys),
            "text": str(text).strip(),
        })
    items.sort(key=lambda item: (item["y"], item["x"]))

    rows: list[list[dict]] = []
    for item in items:
        if not rows:
            rows.append([item])
            continue
        current = rows[-1]
        ref_y = sum(entry["y"] for entry in current) / len(current)
        tolerance = max(10.0, item["height"] * 0.6, current[0]["height"] * 0.6)
        if abs(item["y"] - ref_y) <= tolerance:
            current.append(item)
        else:
            rows.append([item])

    lines = []
    for row in rows:
        row.sort(key=lambda entry: entry["x"])
        lines.append("  ".join(entry["text"] for entry in row))
    return lines


# A phone photo of a lab report is often 1080x2400. The detector resizes into a fixed input
# anyway, so the full frame only costs time and RAM — the two things a small instance lacks.
MAX_OCR_SIDE = 1600


def _downscale_for_ocr(data: bytes) -> bytes:
    """Shrink oversized images before OCR; on any doubt the original bytes are used."""
    if not _available("PIL"):
        return data
    try:
        from PIL import Image

        with Image.open(io.BytesIO(data)) as image:
            if max(image.size) <= MAX_OCR_SIDE:
                return data
            scale = MAX_OCR_SIDE / float(max(image.size))
            size = (max(1, int(image.width * scale)), max(1, int(image.height * scale)))
            resized = image.convert("RGB").resize(size, Image.LANCZOS)
            buffer = io.BytesIO()
            resized.save(buffer, format="PNG", optimize=True)
            return buffer.getvalue()
    except Exception:
        return data


def _rapidocr_text(data: bytes) -> tuple[str, float] | None:
    engine = _rapidocr()
    if engine is None:
        return None
    try:
        result, _ = engine(_downscale_for_ocr(data))
    except Exception:
        return None
    if not result:
        return None
    lines = _group_ocr_rows(result)
    text = "\n".join(lines)
    if len(text.strip()) < 3:
        return None
    try:
        confidence = min(float(row[2]) for row in result)
    except Exception:
        confidence = None
    return text, confidence


def _rapidocr_pdf(data: bytes, max_pages: int = 3) -> tuple[str, float] | None:
    """Render scanned PDF pages and OCR them. Never used when a text layer exists."""
    if not _available("pymupdf") and not _available("fitz"):
        return None
    try:
        try:
            import pymupdf as fitz
        except ImportError:  # pragma: no cover - older installs
            import fitz  # type: ignore

        document = fitz.open(stream=data, filetype="pdf")
    except Exception:
        return None

    texts: list[str] = []
    confidences: list[float] = []
    try:
        for index, page in enumerate(document):
            if index >= max_pages:
                break
            pixmap = page.get_pixmap(dpi=200)
            outcome = _rapidocr_text(pixmap.tobytes("png"))
            if outcome:
                texts.append(outcome[0])
                if outcome[1] is not None:
                    confidences.append(outcome[1])
    finally:
        try:
            document.close()
        except Exception:
            pass
    if not texts:
        return None
    return "\n".join(texts), (min(confidences) if confidences else None)


def ocr_status() -> dict:
    """What can actually read an image on this host, without initialising models."""
    return {
        "engine": OCR_ENGINE if _available("rapidocr_onnxruntime") else None,
        "rapidocr": _available("rapidocr_onnxruntime"),
        "pdf_text_layer": _available("pypdf") or _available("pymupdf") or _available("fitz"),
        "pdf_render": _available("pymupdf") or _available("fitz"),
        "tesseract_binary": bool(shutil.which("tesseract")),
        "sarvam_vision": bool(settings.sarvam_api_key),
        "note": ("RapidOCR runs PaddleOCR PP-OCR v4 models locally via ONNX Runtime. Sarvam Vision "
                 "is the managed alternative and is used only when its endpoint is provisioned."),
    }


def extract_text(data: bytes, content_type: str, filename: str) -> ExtractedText:
    is_pdf = content_type == "application/pdf" or filename.lower().endswith(".pdf")
    if is_pdf:
        text = _pdf_text(data)
        if text and len(text.strip()) > 30:
            return ExtractedText(text=text, engine="pypdf_text_layer", confidence=None)
        scanned = _rapidocr_pdf(data)
        if scanned:
            return ExtractedText(text=scanned[0], engine=OCR_ENGINE, confidence=scanned[1])
        raise UpstreamUnavailable(
            "This PDF has no text layer (it looks scanned) and the local OCR engine could not read "
            "it. Please upload a clearer scan or enter the printed values manually."
        )

    if not (content_type or "").startswith("image/") and not filename.lower().endswith(
        (".jpg", ".jpeg", ".png", ".webp", ".heic")
    ):
        raise UpstreamUnavailable(
            "Only PDF, JPG, PNG or WebP reports can be read. Please upload one of those formats."
        )

    scanned = _rapidocr_text(data)
    if scanned:
        return ExtractedText(text=scanned[0], engine=OCR_ENGINE, confidence=scanned[1])
    text = _tesseract_text(data)
    if text and text.strip():
        return ExtractedText(text=text, engine="tesseract", confidence=None)
    raise UpstreamUnavailable(
        "The image could not be read by the local OCR engine (blur, low contrast or an unusual "
        "layout). Please retake the photo or enter the printed values manually."
    )


def _spaced_candidate(line: str) -> str:
    """Insert the spaces OCR drops when boxes touch.

    Handles common fusions such as ``HbA1c7.2%4.0-5.6`` or ``118mg/dL`` without
    touching legitimate inner digits (``A1c``, ``25-OH``).
    """
    candidate = line
    candidate = re.sub(r"(?<=[A-Za-z])(?=\d+\.\d)", " ", candidate)
    candidate = re.sub(r"(?<=\d)(?=%)", " ", candidate)
    candidate = re.sub(r"(?<=%)(?=\d)", " ", candidate)
    candidate = re.sub(
        r"(?<=\d)(?=(?:mg|g|mL|dL|ng|pg|mmol|µg|ug|IU|U|cells|mm|fL|mIU|sec)/)",
        " ",
        candidate,
    )
    candidate = re.sub(r"(?<=%)(?=-)", " ", candidate)
    return re.sub(r"\s{2,}", " ", candidate)


def parse_lab_values(text: str) -> list[dict]:
    values: list[dict] = []
    for line in (text or "").splitlines():
        stripped = line.strip()
        match = VALUE_LINE.match(stripped) or VALUE_LINE.match(_spaced_candidate(stripped))
        if not match:
            continue
        name = match.group("test").strip(" :-")
        if len(name) < 2 or name.lower() in {"page", "patient", "date", "report", "name", "age"}:
            continue
        num = float(match.group("num"))
        low = float(match.group("low")) if match.group("low") else None
        high = float(match.group("high")) if match.group("high") else None
        flag = "unknown"
        if low is not None and high is not None:
            if num < low:
                flag = "below_range"
            elif num > high:
                flag = "above_range"
            else:
                flag = "within_range"
        values.append({
            "test": name,
            "value": num,
            "prefix": (match.group("value") or "").strip(),
            "unit": (match.group("unit") or "").strip(),
            "reference_low": low,
            "reference_high": high,
            "flag": flag,
        })
    # de-duplicate keeping the first occurrence
    seen, unique = set(), []
    for item in values:
        key = (item["test"].lower(), item["value"])
        if key not in seen:
            seen.add(key)
            unique.append(item)
    return unique


TEST_ALIASES = {
    "hbalc": "hba1c",
    "hbaic": "hba1c",
    "hba1c": "hba1c",
    "haemoglobin": "hemoglobin",
    "hb": "hemoglobin",
    "esr ": "esr",
    "tcholesterol": "cholesterol",
}


def canonical_test_name(name: str) -> str:
    lowered = re.sub(r"\s+", " ", (name or "").lower()).strip()
    return TEST_ALIASES.get(lowered, lowered)


def glossary_for(values: list[dict]) -> list[dict]:
    terms = []
    for item in values:
        name = canonical_test_name(item["test"])
        for key, (title, explanation) in GLOSSARY.items():
            if key in name:
                terms.append({"term": title, "explanation": explanation})
                break
    seen, unique = set(), []
    for term in terms:
        if term["term"] not in seen:
            seen.add(term["term"])
            unique.append(term)
    return unique


def summarize(values: list[dict], *, language: str = "en", filename: str | None = None) -> dict:
    abnormal = [v for v in values if v["flag"] in {"above_range", "below_range"}]
    unknown_flags = [v for v in values if v["flag"] == "unknown"]

    if language == "hi":
        lines = [
            f"इस रिपोर्ट से {len(values)} मान पढ़े गए।" if values else "इस रिपोर्ट से कोई मान नहीं पढ़ा जा सका।",
            f"इनमें {len(abnormal)} मान छपी हुई संदर्भ सीमा से बाहर हैं।" if abnormal else
            ("सभी पढ़े गए मान छपी हुई संदर्भ सीमा के भीतर हैं।" if values else ""),
            "मान बाहर होना अपने आप में कोई बीमारी सिद्ध नहीं करता; योग्य डॉक्टर से चर्चा करें।",
            "OCR से पढ़े गए अंक गलत हो सकते हैं — मूल रिपोर्ट से मिलान करें।",
        ]
    else:
        lines = [
            f"PulseLine read {len(values)} value(s) from this report." if values else
            "PulseLine could not read any structured values from this report.",
            (f"{len(abnormal)} value(s) fall outside the reference range printed on the report."
             if abnormal else ("All values that could be read are within the printed reference range." if values else "")),
            ("Values outside a reference range do not by themselves mean you have a disease; "
             "a qualified doctor should interpret them with your symptoms and history."
             if abnormal else "A qualified doctor should still interpret the report in context."),
            "OCR can misread digits — please compare every extracted value with the original file.",
        ]
    summary = "\n".join(line for line in lines if line)
    return {
        "summary": summary,
        "abnormal_count": len(abnormal),
        "unknown_reference_count": len(unknown_flags),
        "glossary": glossary_for(values),
        "safety": {
            "is_diagnosis": False,
            "note": "This is a reading aid, not a diagnosis or a treatment recommendation.",
        },
    }
