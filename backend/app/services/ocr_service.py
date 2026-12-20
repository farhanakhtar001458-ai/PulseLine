"""Medical report text extraction and structured value parsing.

Engines, in order of preference:
1. PyMuPDF/pypdf for PDFs that contain a real text layer (most lab PDFs).
2. Sarvam Vision when SARVAM_API_KEY is configured (TODO: wire the exact endpoint once
   the account's Vision API access is provisioned — the integration point is marked).
3. Tesseract via pytesseract when the binary is installed on the host.

If none is available the API returns a clear 503 and the UI offers manual entry. PulseLine
never guesses a value it could not read.
"""
from __future__ import annotations

import io
import re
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


def extract_text(data: bytes, content_type: str, filename: str) -> ExtractedText:
    is_pdf = content_type == "application/pdf" or filename.lower().endswith(".pdf")
    if is_pdf:
        text = _pdf_text(data)
        if text and len(text.strip()) > 30:
            return ExtractedText(text=text, engine="pypdf_text_layer", confidence=None)
        if settings.sarvam_api_key:
            # Integration point for Sarvam Vision OCR (scanned PDF).
            raise UpstreamUnavailable(
                "This PDF has no text layer (it looks scanned). Sarvam Vision OCR is configured "
                "but this deployment does not yet have the Vision endpoint provisioned, so the "
                "document cannot be read automatically. Please enter the values manually."
            )
        raise UpstreamUnavailable(
            "This PDF has no text layer. No OCR engine is configured on this server, so the "
            "document cannot be read automatically. Please enter the values manually."
        )

    text = _tesseract_text(data)
    if text and text.strip():
        return ExtractedText(text=text, engine="tesseract", confidence=None)
    raise UpstreamUnavailable(
        "Image OCR is not available on this server (no Tesseract binary and no Sarvam Vision "
        "access). Please upload a text-based PDF or enter the values manually."
    )


def parse_lab_values(text: str) -> list[dict]:
    values: list[dict] = []
    for line in (text or "").splitlines():
        match = VALUE_LINE.match(line.strip())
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


def glossary_for(values: list[dict]) -> list[dict]:
    terms = []
    for item in values:
        name = item["test"].lower()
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
