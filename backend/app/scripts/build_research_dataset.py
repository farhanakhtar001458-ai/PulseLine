"""Build the attributable Bhopal pricing dataset from the research pass of 2026-12-20.

Every price in the output JSON was read from a page that was actually retrieved during
the research pass. Rows are (service_key, raw_name_as_published, standard_price,
discounted_price, note). Nothing here is estimated, interpolated or invented.

Run:  python -m app.scripts.build_research_dataset
"""
from __future__ import annotations

import json
from pathlib import Path

SEED_DIR = Path(__file__).resolve().parents[1] / "data" / "seed"
COLLECTED = "2026-12-20"

SOURCES = [
    {
        "id": "src-choice-mri",
        "publisher": "Choice Pathlab",
        "title": "Diagnostic Services & Price List — MRI Scan (85 tests)",
        "url": "https://choicepathlab.com/services.html?svc=MRI+Scan",
        "source_type": "official_website",
        "retrieved_at": COLLECTED,
        "notes": "Shows a struck-through 'market price' and the Choice Pathlab price (self-described ~40% below market).",
    },
    {
        "id": "src-choice-ct",
        "publisher": "Choice Pathlab",
        "title": "Diagnostic Services & Price List — CT Scan (126 tests)",
        "url": "https://choicepathlab.com/services.html?svc=CT+Scan",
        "source_type": "official_website",
        "retrieved_at": COLLECTED,
        "notes": "Partial list captured (first ~100 rows) during the research pass.",
    },
    {
        "id": "src-choice-usg",
        "publisher": "Choice Pathlab",
        "title": "Diagnostic Services & Price List — Sonography / USG (46 tests)",
        "url": "https://choicepathlab.com/services.html?svc=Sonography",
        "source_type": "official_website",
        "retrieved_at": COLLECTED,
        "notes": "Complete 46-row list captured.",
    },
    {
        "id": "src-choice-path",
        "publisher": "Choice Pathlab",
        "title": "Diagnostic Services & Price List — Other Blood Tests (632 tests)",
        "url": "https://choicepathlab.com/services.html?svc=Other+Blood+Tests",
        "source_type": "official_website",
        "retrieved_at": COLLECTED,
        "notes": "All four content chunks captured during the research pass; only commonly used tests are imported.",
    },
    {
        "id": "src-mribhopal-ct",
        "publisher": "MRI Bhopal Diagnostic Centre",
        "title": "CT Scan in Bhopal — Transparent Pricing (provider-labelled 'Estimated Price')",
        "url": "https://mribhopal.com/ct-scan-in-bhopal",
        "source_type": "official_website",
        "retrieved_at": COLLECTED,
        "notes": "Provider explicitly labels these figures 'Estimated Price'; treated as indicative, not a quotation.",
    },
    {
        "id": "src-mribhopal-services",
        "publisher": "MRI Bhopal Diagnostic Centre",
        "title": "Diagnostic Services — modality starting prices",
        "url": "https://mribhopal.com/services",
        "source_type": "official_website",
        "retrieved_at": COLLECTED,
        "notes": "'STARTS' prices are not protocol-specific and are therefore NOT used for test-level estimates.",
    },
    {
        "id": "src-medifee-mediscan",
        "publisher": "Medifee (third-party directory)",
        "title": "Mediscan Centre — Bhopal rates",
        "url": "https://www.medifee.com/dc/13701-mediscan-centre/",
        "source_type": "third_party_directory",
        "retrieved_at": COLLECTED,
        "notes": "Directory lists a small set of rates. Not confirmed by the provider; treated as unverified.",
    },
    {
        "id": "src-medifee-sanket",
        "publisher": "Medifee (third-party directory)",
        "title": "Sanket MRI Centre — Bhopal rates",
        "url": "https://www.medifee.com/dc/13697-sanket-mri-centre/",
        "source_type": "third_party_directory",
        "retrieved_at": COLLECTED,
        "notes": "Directory listing; not confirmed by the provider.",
    },
    {
        "id": "src-medifee-venus",
        "publisher": "Medifee (third-party directory)",
        "title": "Venus MRI & MDCT Centre — Bhopal rates",
        "url": "https://www.medifee.com/dc/13699-venus-mri-mdct-centre/",
        "source_type": "third_party_directory",
        "retrieved_at": COLLECTED,
        "notes": "Directory listing; not confirmed by the provider.",
    },
    {
        "id": "src-rkmchrc-radio",
        "publisher": "R.K. Hospital and Research Centre",
        "title": "Department of Radio-Diagnosis (no price table published)",
        "url": "https://www.rkmchrc.in/radio.php",
        "source_type": "official_website",
        "retrieved_at": COLLECTED,
        "notes": "Re-checked on 2026-12-20: describes modalities and facilities but publishes no rates. No price rows inserted.",
    },
    {
        "id": "src-rkmchrc-path",
        "publisher": "R.K. Hospital and Research Centre",
        "title": "Department of Pathology (no price table published)",
        "url": "https://www.rkmchrc.in/pathology.php",
        "source_type": "official_website",
        "retrieved_at": COLLECTED,
        "notes": "Re-checked on 2026-12-20: no rates published. No price rows inserted.",
    },
]

# (service_key, raw published name, standard, discounted, note)
CHOICE_MRI = [
    ("mri_brain_plain", "MRI Head", 6830, 4098, "Published as 'MRI Head'. Mapped to MRI Brain Plain by the research team; the provider does not use the word 'Brain' for this row."),
    ("mri_brain_screening", "MRI Brain Screening", 2630, 1578, "Separate screening protocol; kept distinct from plain/contrast brain."),
    ("mri_brain_epilepsy", "MRI Brain with Epilepsy Protocol", 7880, 4728, "Specialised protocol; never merged with plain brain."),
    ("mri_brain_stroke", "MRI Brain with Stroke Protocol", 7880, 4728, "Specialised protocol; never merged with plain brain."),
    ("mri_cervical_spine", "MRI Cervical Spine", 6830, 4098, ""),
    ("mri_dorsal_spine", "MRI Dorsal Spine", 6830, 4098, ""),
    ("mri_lumbar_spine", "MRI LS Spine", 6830, 4098, "Published as 'MRI LS Spine'."),
    ("mri_whole_spine", "MRI Whole Spine", 15750, 9450, ""),
    ("mri_knee", "MRI Knee Joint Single", 6830, 4098, "Single knee."),
    ("mri_shoulder", "MRI Shoulder Single", 6830, 4098, "Single shoulder."),
    ("mri_hip", "MRI Hip Joint", 6830, 4098, ""),
    ("mri_abdomen", "MRI Upper Abdomen", 6830, 4098, "Published as 'MRI Upper Abdomen'."),
    ("mri_pelvis", "MRI Pelvis", 6830, 4098, ""),
    ("mri_whole_abdomen", "MRI Whole Abdomen", 9450, 5670, ""),
    ("mri_angiography", "MRI Angiography", 9980, 5988, ""),
    ("mrcp", "MRCP", 11030, 6618, ""),
    ("mri_cardiac", "MRI Cardiac Scan", 14180, 8508, ""),
    ("mri_prostate", "MRI Prostate", 7350, 4410, ""),
    ("mri_orbit", "MRI Orbit", 6830, 4098, ""),
    ("mri_breast", "MRI of Breast", 6830, 4098, ""),
]

CHOICE_CT = [
    ("ct_brain_plain", "CT Head", 2840, 1704, "Published as 'CT Head'."),
    ("ct_chest", "CT Thorax", 4200, 2520, ""),
    ("ct_hrct_chest", "CT Thorax (High Resolution)", 5250, 3150, "High-resolution protocol."),
    ("ct_abdomen", "CT Whole Abdomen", 5780, 3468, ""),
    ("ct_kub", "CT KUB Region", 4730, 2838, ""),
    ("ct_pns", "CT Para Nasal Sinuses", 4200, 2520, ""),
    ("ct_spine", "CT Whole Spine", 10500, 6300, "Whole-spine CT; regional CT spine rows are priced separately by the provider and were not merged."),
    ("ct_angiography", "CT Angiography", 10500, 6300, ""),
    ("ct_whole_body", "CT Whole Body", 17330, 10398, ""),
    ("ct_coronary_angiography", "CT Coronary Angiogram (Ctca)", 13860, 8316, ""),
]

CHOICE_USG = [
    ("usg_whole_abdomen", "Ultrasound Whole Abdomen (Upper & Lower)", 1260, 756, ""),
    ("usg_upper_abdomen", "Ultrasound Upper Abdomen", 1050, 630, ""),
    ("usg_kub", "Ultrasound K.U.B. Region", 1050, 630, ""),
    ("usg_pelvis", "Ultrasound Pelvic Region", 1050, 630, ""),
    ("usg_pregnancy", "Ultrasound OBS (Pregnancy)", 1050, 630, ""),
    ("usg_nt_scan", "Ultrasound OBS Nuchal Scan", 1390, 834, "NT scan protocol."),
    ("usg_breast", "Sonomammography", 2310, 1386, ""),
    ("usg_thyroid", "Ultrasound for Thyroid", 1620, 972, ""),
]

CHOICE_PATH = [
    ("cbc", "COMPLETE BLOOD COUNT (CBC)", 300, None, ""),
    ("hemoglobin", "HEMOGLOBIN (HB)", 100, None, ""),
    ("esr", "ERYTHROCYTE SEDIMENTATION RATE (ESR)", 100, None, ""),
    ("platelet_count", "PLATELET COUNT", 100, None, ""),
    ("blood_sugar_fasting", "BLOOD GLUCOSE FASTING", 100, None, ""),
    ("blood_sugar_pp", "BLOOD GLUCOSE PP", 100, None, ""),
    ("hba1c", "HBA1C", 550, None, ""),
    ("thyroid_profile", "THYROID PROFILE", 600, None, "Bundled T3/T4/TSH profile as published."),
    ("vitamin_d", "VITAMIN D 25-HYDROXY", 1200, None, "25-OH vitamin D. The provider also lists a '1,25-Di HYDROXY CHOLECALCIFEROL' assay at a different price; the common 25-OH test is used here."),
    ("vitamin_b12", "VITAMIN B12 (CYANOCOBALAMIN)", 850, None, ""),
    ("urine_routine", "URINE EXAMINATION ROUTINE", 100, None, ""),
    ("urine_culture", "CULTURE URINE", 800, None, ""),
    ("d_dimer", "D DIMER", 1500, None, ""),
    ("crp", "CRP QUANTITATIVE", 550, None, ""),
    ("blood_group", "BLOOD GROUP (ABO & Rh TYPING)", 100, None, ""),
]

# Third-party directory rows: (provider, service_key, raw, price, note)
MEDIFEE = [
    ("mediscan-centre", "mri_brain_plain", "MRI Scan (plain brain)", 6000, "Directory row reads 'Rs. 6000.00 (plain brain)'."),
    ("mediscan-centre", "mri_brain_contrast", "MRI Scan (plain brain with contrast)", 8500, "Directory row reads 'plain brain with contrast'."),
    ("mediscan-centre", "ct_brain_plain", "CT Scan (plain brain)", 2200, ""),
    ("mediscan-centre", "ct_brain_contrast", "CT Scan (plain brain with contrast)", 3000, ""),
    ("mediscan-centre", "usg_whole_abdomen", "Sonography (abdomen)", 800, "Directory does not specify upper vs whole abdomen."),
    ("mediscan-centre", "usg_color_doppler", "Sonography (color doppler)", 2000, ""),
    ("sanket-mri-centre", "mri_brain_plain", "MRI Scan (plain brain)", 6000, ""),
    ("sanket-mri-centre", "mri_brain_contrast", "MRI Scan (plain brain with contrast)", 9000, ""),
    ("sanket-mri-centre", "ct_brain_plain", "CT Scan (plain brain)", 2500, ""),
    ("sanket-mri-centre", "ct_brain_contrast", "CT Scan (plain brain with contrast)", 3500, ""),
    ("sanket-mri-centre", "usg_whole_abdomen", "Sonography (abdomen)", 800, "Directory does not specify upper vs whole abdomen."),
    ("venus-mri-mdct", "mri_brain_plain", "MRI Scan (plain brain)", 6000, ""),
    ("venus-mri-mdct", "mri_brain_contrast", "MRI Scan (plain brain with contrast)", 8500, ""),
    ("venus-mri-mdct", "ct_brain_plain", "CT Scan (plain brain)", 2200, ""),
    ("venus-mri-mdct", "ct_brain_contrast", "CT Scan (plain brain with contrast)", 3200, ""),
    ("venus-mri-mdct", "usg_whole_abdomen", "Sonography (abdomen)", 1000, "Directory does not specify upper vs whole abdomen."),
]

MRIBHOPAL_EST = [
    ("ct_brain_plain", "CT Scan Head / Brain (Plain)", 2500, "Provider labels this 'Estimated Price'."),
    ("ct_hrct_chest", "HRCT Chest (Lungs)", 5500, "Provider labels this 'Estimated Price'."),
    ("ct_abdomen", "CT Abdomen & Pelvis", 6500, "Provider labels this 'Estimated Price'."),
    ("ct_pns", "CT PNS (Para Nasal Sinuses)", 5000, "Provider labels this 'Estimated Price'."),
]

MRIBHOPAL_EXACT = [
    ("ecg", "ECG At Home", 500, "Home-visit ECG service, provider states 'starts ₹500'."),
]


def row(provider_slug, service_key, raw, std, disc, source_id, source_url, source_type,
        verification, confidence, price_nature, note, category, match_method="exact_alias"):
    return {
        "provider_slug": provider_slug,
        "service_key": service_key,
        "service_category": category,
        "service_name_raw": raw,
        "standard_price": std,
        "discounted_price": disc,
        "currency": "INR",
        "room_category": None,
        "price_nature": price_nature,
        "source_id": source_id,
        "source_url": source_url,
        "source_type": source_type,
        "verification_status": verification,
        "confidence": confidence,
        "collected_at": COLLECTED,
        "last_verified_at": COLLECTED,
        "valid_until": None,
        "match_method": match_method,
        "notes": note,
    }


def build():
    catalog = json.loads((SEED_DIR / "service_catalog.json").read_text())
    categories = {s["key"]: s["category"] for s in catalog["services"]}
    records = []

    for key, raw, std, disc, note in CHOICE_MRI:
        records.append(row("choice-pathlab", key, raw, std, disc, "src-choice-mri",
                           "https://choicepathlab.com/services.html?svc=MRI+Scan", "official_website",
                           "verified_official_web", "high", "published_price_list", note, categories[key]))
    for key, raw, std, disc, note in CHOICE_CT:
        records.append(row("choice-pathlab", key, raw, std, disc, "src-choice-ct",
                           "https://choicepathlab.com/services.html?svc=CT+Scan", "official_website",
                           "verified_official_web", "high", "published_price_list", note, categories[key]))
    for key, raw, std, disc, note in CHOICE_USG:
        records.append(row("choice-pathlab", key, raw, std, disc, "src-choice-usg",
                           "https://choicepathlab.com/services.html?svc=Sonography", "official_website",
                           "verified_official_web", "high", "published_price_list", note, categories[key]))
    for key, raw, std, disc, note in CHOICE_PATH:
        records.append(row("choice-pathlab", key, raw, std, disc, "src-choice-path",
                           "https://choicepathlab.com/services.html?svc=Other+Blood+Tests", "official_website",
                           "verified_official_web", "high", "published_price_list", note, categories[key],
                           match_method="exact_name"))

    for provider, key, raw, price, note in MEDIFEE:
        src = {"mediscan-centre": "src-medifee-mediscan", "sanket-mri-centre": "src-medifee-sanket",
               "venus-mri-mdct": "src-medifee-venus"}[provider]
        url = {"mediscan-centre": "https://www.medifee.com/dc/13701-mediscan-centre/",
               "sanket-mri-centre": "https://www.medifee.com/dc/13697-sanket-mri-centre/",
               "venus-mri-mdct": "https://www.medifee.com/dc/13699-venus-mri-mdct-centre/"}[provider]
        records.append(row(provider, key, raw, price, None, src, url, "third_party_directory",
                           "unverified_third_party", "low", "third_party_listing", note, categories[key]))

    for key, raw, price, note in MRIBHOPAL_EST:
        records.append(row("mri-bhopal", key, raw, price, None, "src-mribhopal-ct",
                           "https://mribhopal.com/ct-scan-in-bhopal", "official_website",
                           "provider_published_indicative", "medium", "published_estimated_price",
                           note, categories[key]))
    for key, raw, price, note in MRIBHOPAL_EXACT:
        records.append(row("mri-bhopal", key, raw, price, None, "src-mribhopal-services",
                           "https://mribhopal.com/services", "official_website",
                           "verified_official_web", "medium", "published_starting_price",
                           note, categories[key]))

    for i, rec in enumerate(records, start=1):
        rec["id"] = f"pr-{i:04d}"

    (SEED_DIR / "research_sources.json").write_text(json.dumps(
        {"dataset_version": "bhopal-2026-12-20", "sources": SOURCES}, indent=2, ensure_ascii=False))
    (SEED_DIR / "pricing_records.json").write_text(json.dumps(
        {"dataset_version": "bhopal-2026-12-20", "collected_at": COLLECTED,
         "records": records}, indent=2, ensure_ascii=False))

    print(f"wrote {len(records)} pricing records and {len(SOURCES)} sources")
    from collections import Counter
    print(Counter(r["provider_slug"] for r in records))
    print(Counter(r["service_key"] for r in records).most_common(6))


if __name__ == "__main__":
    build()
