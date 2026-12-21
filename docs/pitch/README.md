# Hack X Craft pitch deck (E-SUMMIT'26)

Submission for **HACK X CRAFT**, LNCT Group E-SUMMIT'26 — PDF, six slides, the eight required
points folded in.

| File | Use |
|---|---|
| `PulseLine-HACKXCRAFT-E-SUMMIT26.pdf` | **upload this** (the submission format asks for a PDF) |
| `PulseLine-HACKXCRAFT-E-SUMMIT26.pptx` | editable deck, speaker notes on every slide |
| `../../tools/make_pitch_deck.py` | the generator — one slide model renders both files |

## Slide → required point

| # | Slide | Covers |
|---|---|---|
| 1 | PulseLine | 01 Title & Team |
| 2 | Problem statement | 02 Problem statement |
| 3 | The traceable price | 03 Solution & approach |
| 4 | Tech stack | 04 Tech stack |
| 5 | Business model | 05 Business model |
| 6 | Judge it live | 06 GitHub · 07 Live demo · 08 Live video |

## Two fields to fill before submitting

1. **Slide 1, team line** — `Team PulseLine · add member names here` (amber). Replace with the
   members' names; the event requires "Title & Team".
2. **Slide 6, video card** — `add your 60-second demo link` (amber). Paste the video URL.

Both are plain text in the `.pptx`; no layout will break. Editing the`.pptx` directly is fine — the
generator is only needed if you want to change the wording everywhere at once.

## Facts on the slides (all reproducible)

| Claim | Where it comes from |
|---|---|
| 30,292 facilities, 3,478 CGHS/PM-JAY rates | `docs/DATA_INGESTION.md`, README |
| 703 cities/districts searchable | README (directory + estimator selectors) |
| 87 services, 83 attributed price records, 20 providers | `service_catalog.json` (87), `pricing_records.json` (74 seeded) + 9 promoted rows (`docs/PRICING_DOCUMENT_INTAKE.md`) |
| CT head (plain), Bhopal, ₹1,704–₹2,500, 5 providers, 47% spread | `/costs/estimate`, city-scoped; (2500−1704)/1704 = 47% |
| Gate 300 records / 25 procedures — model not served | `docs/COST_ENGINE_INTEGRATION.md`, `/costs/engine-status` |
| 330 backend tests, 2 skipped | `docs/TEST_RESULTS.md` |
| Family sharing: read-only, per data class, hashed single-use invites | `docs/FAMILY_SHARING.md` |
| Live demo `pulseline-seven.vercel.app` | `docs/PRODUCTION_DEPLOYMENT_REPORT.md` |

**Honest caveats kept in the deck:** the pricing on slide 5 is labelled a proposed model (no billing
is built), and the last slide says the family endpoints need the Render service redeployed before
they answer on the public demo.

## Regenerating

Requires `python-pptx` and `reportlab` (deck tooling only — not app dependencies). The PDF body font
is DejaVu Sans, which carries the ₹ glyph.

```bash
pip install python-pptx reportlab
python3 tools/make_pitch_deck.py
```

The canvas is 960 × 540 pt (13.333 × 7.5 in, 16:9), so the same coordinates drive both renderers.
