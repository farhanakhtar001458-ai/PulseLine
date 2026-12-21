"""Generate the PulseLine pitch deck for HACK X CRAFT (E-SUMMIT'26).

One slide model -> two outputs (PPTX for editing, PDF for submission). Canvas is 960x540 pt
(13.333 x 7.5 in, 16:9), so the same coordinates drive both renderers.

    python3 tools/make_pitch_deck.py

Extra deps (not app dependencies): python-pptx, reportlab. PDF body font: DejaVu Sans, which
carries the rupee glyph and arrows.
"""
from __future__ import annotations

import os

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Emu, Inches, Pt
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as rl_canvas

# --------------------------------------------------------------------------- palette & type
INK = "#0B2328"
INK_TEXT = "#0D2D33"
TEAL = "#087F8C"
TEAL_DEEP = "#064E56"
TEAL_LIGHT = "#5FC7BC"
MINT = "#16845B"
MINT_SOFT = "#E7F5EF"
PAPER = "#F7FAF9"
WHITE = "#FFFFFF"
LINE = "#DFE9E6"
MUTED = "#4F6B72"
MUTED_LIGHT = "#9CB6B8"
AMBER = "#A9680A"
AMBER_SOFT = "#FBF2E3"
ALERT = "#B42332"
DARK_CARD = "#103338"
DARK_LINE = "#1E4A50"

FONT_REG = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

W, H = 960.0, 540.0
M = 60.0  # page margin


def _rgb(hex_value: str) -> RGBColor:
    return RGBColor.from_string(hex_value.lstrip("#").upper())


def _hex(hex_value: str) -> tuple[float, float, float]:
    h = hex_value.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


# ------------------------------------------------------------------------------- slide model
# Ops: ("rect", x, y, w, h, fill, stroke, radius)
#      ("text", x, y, w, h, text, size, color, bold, align, leading, anchor)
#      ("line", x1, y1, x2, y2, color, width)
def rect(x, y, w, h, fill=None, stroke=None, radius=0):
    return ("rect", x, y, w, h, fill, stroke, radius)


def text(x, y, w, h, body, size=12, color=INK_TEXT, bold=False, align="l",
         leading=1.30, anchor="t"):
    return ("text", x, y, w, h, body, size, color, bold, align, leading, anchor)


def line(x1, y1, x2, y2, color=LINE, width=1.0):
    return ("line", x1, y1, x2, y2, color, width)


def bullet_row(number, title, detail, y, *, accent=TEAL, width=470.0, x=M):
    ops = [
        rect(x, y - 2, 22, 22, accent, None, 11),
        text(x, y + 3.4, 22, 12, str(number), 9.5, WHITE, True, "c", 1.0),
        text(x + 34, y - 3, width, 18, title, 12.5, INK_TEXT, True, "l", 1.0),
        text(x + 34, y + 15, width, 26, detail, 10.4, MUTED, False, "l", 1.22),
    ]
    return ops


def footer(index: int) -> list:
    return [
        line(M, 500, W - M, 500, LINE, 1),
        text(M, 510, 520, 14, "PulseLine  ·  HACK X CRAFT  ·  E-SUMMIT'26", 8.4, MUTED, False, "l", 1.0),
        text(W - M - 90, 510, 90, 14, f"{index:02d} / 06", 8.4, MUTED, False, "r", 1.0),
    ]


def header(eyebrow: str, headline: str, sub: str | None = None) -> list:
    ops = [
        text(M, 44, 700, 14, eyebrow, 9.6, TEAL, True, "l", 1.0),
        text(M, 62, W - 2 * M, 62, headline, 27, INK_TEXT, True, "l", 1.12),
    ]
    if sub:
        ops.append(text(M, 126, W - 2 * M - 40, 22, sub, 12.2, MUTED, False, "l", 1.25))
    return ops


def slide_1() -> list:
    ops = [
        rect(0, 0, W, H, INK, None, 0),
        # brand pulse mark
        rect(M, 52, 30, 30, TEAL, None, 8),
        line(M + 7, 67, M + 12, 67, WHITE, 2),
        line(M + 12, 67, M + 15, 60, WHITE, 2),
        line(M + 15, 60, M + 19, 74, WHITE, 2),
        line(M + 19, 74, M + 22, 67, WHITE, 2),
        line(M + 22, 67, M + 24, 67, WHITE, 2),
        text(M, 96, 700, 14, "HACK X CRAFT  ·  E-SUMMIT'26  ·  LNCT GROUP", 9.6, TEAL_LIGHT, True, "l", 1.0),
        text(M - 4, 120, 620, 84, "PulseLine", 66, WHITE, True, "l", 1.0),
        line(M, 214, M + 150, 214, TEAL, 3),
        text(M, 232, 560, 30, "Healthcare navigation with prices you can trace.", 19.5, WHITE, False, "l", 1.2),
        text(M, 274, 560, 20, "Bhopal, Madhya Pradesh  ·  Hindi · English · Hinglish", 10.6, MUTED_LIGHT, False, "l", 1.2),

        # stat chips
        rect(M, 330, 214, 78, DARK_CARD, DARK_LINE, 10),
        text(M + 16, 344, 180, 26, "30,292", 23, WHITE, True, "l", 1.0),
        text(M + 16, 374, 180, 16, "facilities indexed", 9.4, MUTED_LIGHT, False, "l", 1.0),
        rect(M + 230, 330, 214, 78, DARK_CARD, DARK_LINE, 10),
        text(M + 246, 344, 180, 26, "703", 23, WHITE, True, "l", 1.0),
        text(M + 246, 374, 180, 16, "cities & districts searchable", 9.4, MUTED_LIGHT, False, "l", 1.0),
        rect(M + 460, 330, 214, 78, DARK_CARD, DARK_LINE, 10),
        text(M + 476, 344, 180, 26, "87", 23, WHITE, True, "l", 1.0),
        text(M + 476, 374, 180, 16, "services · 83 traced prices", 9.4, MUTED_LIGHT, False, "l", 1.0),

        text(M, 452, 560, 16, "Team PulseLine  ·  add member names here  ·  21 Dec 2026", 10.4, "#E7B15A", False, "l", 1.0),
        text(M, 470, 560, 16, "github.com/farhanakhtar001458-ai/PulseLine   ·   pulseline-seven.vercel.app", 9.2, MUTED_LIGHT, False, "l", 1.0),

        # real product output card
        rect(608, 120, 292, 196, WHITE, None, 12),
        text(628, 138, 250, 16, "CT head (plain)  ·  Bhopal", 10.2, MUTED, True, "l", 1.0),
        rect(628, 158, 62, 18, MINT_SOFT, None, 9),
        text(628, 161, 62, 12, "traced", 8.4, MINT, True, "c", 1.0),
        text(628, 182, 250, 36, "₹1,704 – ₹2,500", 25, TEAL_DEEP, True, "l", 1.0),
        text(628, 218, 250, 16, "published price list  ·  5 providers", 9.2, MUTED, False, "l", 1.0),
        line(628, 240, 878, 240, LINE, 1),
        text(628, 248, 250, 34, "choicepathlab.com · mribhopal.com\nmedifee.com · each with a date", 8.2, MUTED, False, "l", 1.28),
        text(628, 288, 250, 16, "PulseLine refuses to guess the rest.", 8.6, TEAL, True, "l", 1.0),
    ]
    return ops


def slide_2() -> list:
    ops = header(
        "02  ·  PROBLEM STATEMENT",
        "You can find a hospital in seconds.\nYou cannot find the price.",
        "And the products that try either hide the number or invent it.",
    )
    cards = [
        (M, "What a patient asks", TEAL, [
            "Who treats this, here?",
            "What will it cost me, here?",
            "What do I do next?",
            "All three need local price data — not a generic essay.",
        ]),
        (M + 268, "What exists today", AMBER, [
            "Aggregators: “starting from ₹—”, no source, no date.",
            "Hospital sites: tariff PDFs, never per-procedure.",
            "The open ML model is US SPARCS — dollars, US insurance.",
            "Nobody says “I don't have this price.”",
        ]),
        (M + 536, "What we measured", MINT, [
            "Same CT head (plain), one city.",
            "5 Bhopal providers, ₹1,704 to ₹2,500.",
            "A 47% spread — and no consumer surface shows it with sources.",
            "Same scan, half the money — if you can see it.",
        ]),
    ]
    for x, title, accent, items in cards:
        ops.append(rect(x, 168, 244, 196, WHITE, LINE, 12))
        ops.append(rect(x + 16, 184, 4, 16, accent, None, 2))
        ops.append(text(x + 26, 181, 200, 20, title, 11.4, INK_TEXT, True, "l", 1.0))
        body = "\n\n".join(items)
        ops.append(text(x + 16, 208, 212, 150, body, 9.8, MUTED, False, "l", 1.34))

    ops += [
        rect(M, 384, 828, 54, INK, None, 10),
        text(M + 20, 400, 790, 22,
             "₹1,704  →  ₹2,500   for the same CT head in one city, with five traceable sources.",
             13.4, WHITE, True, "l", 1.0),
        text(M, 452, 828, 22,
             "Source: PulseLine pricing dataset, 21 Dec 2026 · 83 attributed records · service ct_brain_plain, Bhopal.",
             8.6, MUTED, False, "l", 1.0),
    ]
    return ops + footer(2)


def slide_3() -> list:
    ops = header(
        "03  ·  SOLUTION",
        "A traceable price — or an honest “I don't have it”.",
        "Five decisions that make that sentence true in production, not just on a slide.",
    )
    rows = [
        ("Ask in your language",
         "Hindi, English or Hinglish. Answers come from the database, not from generic text."),
        ("Price with provenance",
         "Every rupee carries source URL, source type, retrieval date and verification tier."),
        ("City-scoped by construction",
         "A Nagpur government tariff can never set the floor of a Bhopal private range."),
        ("A model that admits it",
         "Gate: 300 records across 25 procedures. Until then the ML model is never served."),
        ("Family sharing, read-only",
         "Reports, plans, appointments per data class; single-use hashed invites."),
    ]
    y = 162.0
    for i, (title, detail) in enumerate(rows, start=1):
        ops += bullet_row(i, title, detail, y, width=470)
        y += 48

    ops += [
        rect(600, 152, 288, 138, WHITE, LINE, 12),
        text(620, 170, 250, 20, "What we refuse to do", 11.4, INK_TEXT, True, "l", 1.0),
        text(620, 194, 250, 130,
             "×   publish a price without a URL\n\n"
             "×   merge plain CT with contrast CT\n\n"
             "×   present a USD model as an INR price\n\n"
             "×   ship seeded or synthetic prices",
             9.8, MUTED, False, "l", 1.34),
        rect(M, 424, 828, 44, INK, None, 10),
        text(M + 20, 436, 790, 22,
             "83 attributed records  ·  20 providers  ·  87 services  ·  330 backend tests  ·  0 invented prices",
             11.6, WHITE, True, "l", 1.0),
    ]
    return ops + footer(3)


def slide_4() -> list:
    ops = header(
        "04  ·  TECH STACK",
        "Boring where it must be, careful where it counts.",
        "One Next.js app, one FastAPI service, PostgreSQL with pgvector — and an evidence trail through all of it.",
    )
    stack = [
        ("FRONTEND", "Next.js 14 App Router · TypeScript · Tailwind design system · Vercel"),
        ("BACKEND", "FastAPI · SQLAlchemy 2 · PostgreSQL 16 + pgvector · JWT + RBAC · Render"),
        ("DATA", "30,292-facility directory · 3,478 CGHS/PM-JAY rates · 87-service catalogue · provenance schema"),
        ("AI / ML", "scikit-learn · XGBoost + quantile intervals · Gemini with grounded fallback · PaddleOCR · Sarvam voice"),
        ("QUALITY", "330 backend tests · additive-only schema changes · rate limiting · audit log"),
    ]
    y = 164.0
    for label, body in stack:
        ops.append(text(M, y + 2, 96, 16, label, 8.8, TEAL, True, "l", 1.0))
        ops.append(text(M + 104, y - 1, 700, 26, body, 10.9, INK_TEXT, False, "l", 1.28))
        ops.append(line(M, y + 30, W - M, y + 30, LINE, 0.8))
        y += 46

    ops += [
        text(M, 404, 220, 16, "REQUEST PATH", 8.8, TEAL, True, "l", 1.0),
        rect(M, 420, 828, 40, WHITE, LINE, 9),
        text(M + 18, 430, 800, 20,
             "ingest & verify     →     provenance store     →     city-scoped price engine     →     "
             "model gate     →     API     →     web / PWA",
             10.4, TEAL_DEEP, True, "l", 1.0),
        text(M, 472, 828, 16,
             "No model touches a price until the gate passes; emergency questions skip the model and return 108 / 112.",
             9.2, MUTED, False, "l", 1.0),
    ]
    return ops + footer(4)


def slide_5() -> list:
    ops = header(
        "05  ·  BUSINESS MODEL",
        "Sell trust, not estimates.",
        "Three revenue lines on one asset: a provenance graph that only grows by doing the work others skip.",
    )
    cards = [
        (M, "Families  ·  B2C", TEAL, [
            "Free: search, compare, published ranges, refusal messages.",
            "Care+ ₹99 / month: family sharing, saved plans, price-drop alerts, PDF export.",
            "Distribution: organic search + the WhatsApp invite loop that already exists in the product.",
        ]),
        (M + 268, "Providers  ·  B2B", AMBER, [
            "₹2,000 – ₹15,000 / month verified listing by hospital or lab tier.",
            "A facility claims its own price sheet, gets a verified badge and intent traffic.",
            "Upsell: per-service campaigns and quotation capture (already modelled in the API).",
        ]),
        (M + 536, "Payers & employers  ·  API", MINT, [
            "Per-1,000-call city price benchmarks for insurers, TPAs and corporate health benefits.",
            "Same governed data, no PHI: only public published prices.",
            "Add-on: white-label transparency widget for state schemes and NGOs.",
        ]),
    ]
    for x, title, accent, items in cards:
        ops.append(rect(x, 162, 244, 186, WHITE, LINE, 12))
        ops.append(rect(x + 16, 178, 4, 16, accent, None, 2))
        ops.append(text(x + 26, 175, 210, 20, title, 11.4, INK_TEXT, True, "l", 1.0))
        ops.append(text(x + 16, 202, 212, 140, "\n\n".join(items), 9.6, MUTED, False, "l", 1.32))

    ops += [
        rect(M, 386, 404, 66, WHITE, LINE, 10),
        text(M + 16, 398, 372, 16, "WEDGE, THEN LAND", 8.6, TEAL, True, "l", 1.0),
        text(M + 16, 414, 372, 34,
             "Bhopal first with dense verified prices, then Madhya Pradesh via labelled CGHS/PM-JAY "
             "modelled estimates in 703 cities.", 9.4, MUTED, False, "l", 1.2),
        rect(M + 424, 386, 404, 66, WHITE, LINE, 10),
        text(M + 440, 398, 372, 16, "WHY IT HOLDS", 8.6, TEAL, True, "l", 1.0),
        text(M + 440, 414, 372, 34,
             "The moat is the boring part: source-by-source verification, quarantine reasons and a "
             "model that is allowed to say no.", 9.4, MUTED, False, "l", 1.2),
        text(M, 466, 828, 16,
             "Proposed pricing model — no billing is live in this build.", 8.4, AMBER, False, "l", 1.0),
    ]
    return ops + footer(5)


def slide_6() -> list:
    ops = header(
        "06  ·  REPOSITORY  ·  LIVE DEMO  ·  VIDEO",
        "Judge it live, in 60 seconds.",
        "The demo is the argument: ask for a price and watch what it does when it has none.",
    )
    links = [
        (M, "GITHUB REPOSITORY", "github.com/farhanakhtar001458-ai/PulseLine", TEAL, False),
        (M + 268, "LIVE DEMO", "pulseline-seven.vercel.app", TEAL, False),
        (M + 536, "LIVE VIDEO", "add your 60-second demo link", AMBER, True),
    ]
    for x, label, value, accent, pending in links:
        ops.append(rect(x, 162, 244, 62, WHITE, LINE, 10))
        ops.append(text(x + 14, 172, 210, 14, label, 8.2, accent, True, "l", 1.0))
        ops.append(text(x + 14, 188, 218, 28, value, 9.0, INK_TEXT, pending, "l", 1.2))

    ops += [
        text(M, 244, 500, 16, "TRY THIS, IN ORDER", 8.8, TEAL, True, "l", 1.0),
        rect(M, 262, 828, 88, WHITE, LINE, 10),
        text(M + 18, 274, 790, 70,
             "1    Estimator → “CT head (plain)” → Bhopal: ₹1,704 – ₹2,500, five providers, each with a source link.\n\n"
             "2    Switch the city to Indore: ct_brain_plain returns no_price_data instead of borrowing a Bhopal number.\n\n"
             "3    Directory → search any pincode across 30,292 facilities; a directory listing is never shown as a price.",
             9.5, MUTED, False, "l", 1.15),
        text(M, 362, 828, 18,
             "Also in this build: read-only family sharing (single-use invites, per-data-class switches), "
             "cost-intelligence endpoint, Hindi voice input when SARVAM_API_KEY is set.",
             8.8, MUTED, False, "l", 1.0),
        line(M, 392, W - M, 392, LINE, 1),
        text(M, 408, 828, 34, "PulseLine never invents a price. That is the product.", 21, TEAL_DEEP, True, "l", 1.0),
        text(M, 446, 828, 16,
             "Next: 300 records across 25 procedures unlocks the first served model, then Indore and Jabalpur.",
             9.0, MUTED, False, "l", 1.0),
        text(M, 468, 828, 16,
             "Every claim on these slides is reproducible from the repository: docs/LIMITATIONS.md and "
             "docs/TEST_RESULTS.md list what is not done, too.",
             8.6, MUTED, False, "l", 1.0),
    ]
    return ops + footer(6)


SLIDES = [slide_1, slide_2, slide_3, slide_4, slide_5, slide_6]

# Speaker notes (PPTX only). These carry the caveats a judge may ask about.
NOTES = [
    "Team: replace 'add member names here' before submitting. Repo and demo are live; the demo link "
    "is the deployed Vercel app. One-line pitch: PulseLine answers what a test costs here, and says "
    "so when it cannot.",
    "Where the numbers come from: 83 attributed price records (74 seeded + 9 promoted this week from "
    "a Maharashtra government charge guide), 20 providers, 87 services. The 47% spread is "
    "(2500 - 1704) / 1704 for ct_brain_plain across the 5 Bhopal providers that publish a price.",
    "The gate is 300 records across 25 procedures. We are at 83, so no ML model is served: the range "
    "is statistics over published records, labelled as such. Family sharing shipped this week — "
    "read-only, per data class, single-use hashed invites.",
    "330 backend tests pass, 2 skipped (OCR needs a system library). Schema changes are additive: "
    "init_db create_all adds tables, and no production table has ever been altered or dropped. The "
    "ML harness and the pricing engine are separate so the model can be silenced by governance.",
    "Pricing on this slide is the proposed model — there is no billing in the build. Family sharing "
    "is the natural paid hook because it turns one patient into a household account.",
    "Best 60 seconds: Estimator -> CT head (plain) -> Bhopal (range + sources), then switch to "
    "Indore to show the refusal. Family endpoints need the Render service redeployed; estimator, "
    "directory and rates are live on the demo.",
]


# ---------------------------------------------------------------------------- pptx renderer
ALIGN = {"l": PP_ALIGN.LEFT, "c": PP_ALIGN.CENTER, "r": PP_ALIGN.RIGHT}


def _emu(value: float):
    return Emu(int(round(value * 12700)))  # 1 pt = 12700 EMU


def render_pptx(path: str) -> None:
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    for index, builder in enumerate(SLIDES):
        ops = builder()
        slide = prs.slides.add_slide(blank)
        background = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, prs.slide_height)
        background.fill.solid()
        background.fill.fore_color.rgb = _rgb(PAPER)
        background.line.fill.background()

        for op in ops:
            kind = op[0]
            if kind == "rect":
                _, x, y, w, h, fill, stroke, radius = op
                if fill is None and stroke is None:
                    continue
                shape_type = MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE
                shape = slide.shapes.add_shape(shape_type, _emu(x), _emu(y), _emu(w), _emu(h))
                if radius:
                    shape.adjustments[0] = min(0.5, radius / min(w, h))
                if fill:
                    shape.fill.solid()
                    shape.fill.fore_color.rgb = _rgb(fill)
                else:
                    shape.fill.background()
                if stroke:
                    shape.line.color.rgb = _rgb(stroke)
                    shape.line.width = Pt(0.75)
                else:
                    shape.line.fill.background()
                shape.shadow.inherit = False
            elif kind == "line":
                _, x1, y1, x2, y2, color, width = op
                from pptx.enum.shapes import MSO_CONNECTOR

                connector = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, _emu(x1), _emu(y1), _emu(x2), _emu(y2))
                connector.line.color.rgb = _rgb(color)
                connector.line.width = Pt(width)
            elif kind == "text":
                _, x, y, w, h, body, size, color, bold, align, leading, anchor = op
                box = slide.shapes.add_textbox(_emu(x), _emu(y), _emu(w), _emu(h))
                frame = box.text_frame
                frame.word_wrap = True
                frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = 0
                frame.vertical_anchor = MSO_ANCHOR.MIDDLE if anchor == "m" else MSO_ANCHOR.TOP
                for i, chunk in enumerate(str(body).split("\n")):
                    paragraph = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
                    paragraph.alignment = ALIGN[align]
                    paragraph.line_spacing = leading
                    run = paragraph.add_run()
                    run.text = chunk
                    run.font.size = Pt(size)
                    run.font.bold = bold
                    run.font.name = "Inter"
                    run.font.color.rgb = _rgb(color)
        slide.notes_slide.notes_text_frame.text = NOTES[index]
    prs.save(path)


# ----------------------------------------------------------------------------- pdf renderer
def render_pdf(path: str) -> None:
    pdfmetrics.registerFont(TTFont("Deck", FONT_REG))
    pdfmetrics.registerFont(TTFont("Deck-Bold", FONT_BOLD))
    pdfmetrics.registerFontFamily("Deck", normal="Deck", bold="Deck-Bold")

    pdf = rl_canvas.Canvas(path, pagesize=(W, H))
    pdf.setTitle("PulseLine — HACK X CRAFT, E-SUMMIT'26")
    pdf.setAuthor("Team PulseLine")
    pdf.setSubject("Healthcare navigation with prices you can trace")

    def wrap(body: str, size: float, width: float, bold: bool) -> list[str]:
        font = "Deck-Bold" if bold else "Deck"
        out: list[str] = []
        for raw in body.split("\n"):
            if not raw:
                out.append("")
                continue
            words, current = raw.split(" "), ""
            for word in words:
                candidate = f"{current} {word}".strip()
                if pdfmetrics.stringWidth(candidate, font, size) <= width or not current:
                    current = candidate
                else:
                    out.append(current)
                    current = word
            out.append(current)
        return out

    for index, builder in enumerate(SLIDES):
        ops = builder()
        pdf.setFillColorRGB(*_hex(INK if index == 0 else PAPER))
        pdf.rect(0, 0, W, H, stroke=0, fill=1)
        for op in ops:
            kind = op[0]
            if kind == "rect":
                _, x, y, w, h, fill, stroke, radius = op
                if fill is None and stroke is None:
                    continue
                if fill:
                    pdf.setFillColorRGB(*_hex(fill))
                if stroke:
                    pdf.setStrokeColorRGB(*_hex(stroke))
                    pdf.setLineWidth(0.8)
                if radius:
                    pdf.roundRect(x, H - y - h, w, h, radius, stroke=1 if stroke else 0, fill=1 if fill else 0)
                else:
                    pdf.rect(x, H - y - h, w, h, stroke=1 if stroke else 0, fill=1 if fill else 0)
            elif kind == "line":
                _, x1, y1, x2, y2, color, width = op
                pdf.setStrokeColorRGB(*_hex(color))
                pdf.setLineWidth(width)
                pdf.line(x1, H - y1, x2, H - y2)
            elif kind == "text":
                _, x, y, w, h, body, size, color, bold, align, leading, anchor = op
                font = "Deck-Bold" if bold else "Deck"
                lines = wrap(str(body), size, w, bold)
                line_height = size * leading
                block = line_height * max(1, len(lines))
                baseline = H - y - size * 0.82
                if anchor == "m":
                    baseline -= (h - block) / 2
                pdf.setFont(font, size)
                pdf.setFillColorRGB(*_hex(color))
                for i, chunk in enumerate(lines):
                    ty = baseline - i * line_height
                    if align == "c":
                        pdf.drawCentredString(x + w / 2, ty, chunk)
                    elif align == "r":
                        pdf.drawRightString(x + w, ty, chunk)
                    else:
                        pdf.drawString(x, ty, chunk)
        pdf.showPage()
    pdf.save()


def main() -> None:
    out_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "pitch")
    os.makedirs(out_dir, exist_ok=True)
    pptx_path = os.path.join(out_dir, "PulseLine-HACKXCRAFT-E-SUMMIT26.pptx")
    pdf_path = os.path.join(out_dir, "PulseLine-HACKXCRAFT-E-SUMMIT26.pdf")
    render_pptx(pptx_path)
    render_pdf(pdf_path)
    for path in (pptx_path, pdf_path):
        print(f"{path}  ({os.path.getsize(path) / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
