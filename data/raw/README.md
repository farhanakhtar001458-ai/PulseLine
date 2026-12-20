# Raw ingestion files

`scripts/ingest_healthcare_data.py` reads these files first and only downloads a source when the
file is absent. They are deliberately **not committed** (the directory is git-ignored): government
PDFs/CSVs are large and have their own terms. Processed, deduplicated backups live in
`../processed/`.

| Expected file | Source | How this run obtained it | SHA-256 |
| --- | --- | --- | --- |
| `hospital_directory.csv` | AIKosh National Hospital Directory (NIHFW/NHP, geo-coded) | Public GitHub mirror of the NHP CSV, because the AIKosh host was unreachable from this sandbox. 30,273 rows. | `1136ffe3f85a2d16d455dc8d6ed8587d5868edf4eb11174237420584a8942f97` |
| `cghs_rate_2025.pdf` | CGHS OM 03.10.2025, Annexure-I (effective 13.10.2025) | Public GitHub mirror of the official 123-page Tier-I schedule. 1,998 table rows + 5 Annexure-III room/ICU charges. | `7ced56e4a0c970e4d108e3df4f239c006abc714fdd536dfe8a53ca6bfc933b14` |
| `hbp_package_rates.csv` | PM-JAY HBP 2022 package master (1,602 extracted rows) | Public extraction of the NHA master PDF; 1,401 rows with a positive package amount. | `05c8f44e8599133ca751239655a50bf0061901f3f65519f8fde6212ee90fd399` |
| `cghs_radiology_2023.pdf` | CGHS radiology OM dated 19.06.2023 (36 investigations) | Optional. Place the downloaded PDF here; the parser accepts the PDF table. | — |
| `cghs_bhopal_2024.pdf` | CGHS Bhopal schedule updated 01.02.2024 | Optional. Place the downloaded PDF here; the Bhopal parser accepts the PDF table. | — |
| `kaggle_hospitals.csv` | Kaggle Hospitals in India | Not downloaded: Kaggle login/CAPTCHA. Manual download only. | — |
| `kaggle_readmission.csv` | Kaggle India Hospital Readmission 2015–2024 | Not downloaded: login/CAPTCHA. This is synthetic billing, so it is never ingested as a verified price. | — |
| `dataful_hmis.csv` | Dataful HMIS public health facilities | Not ingestible as a directory: the published dataset is 46,498 district-level **counts** of facility types, with no hospital names or coordinates. | — |

## Provenance rule

Every row in `hospitals` and `medical_rates` stores the **official** `source_url`, not the mirror
URL. The mirror used to obtain the bytes is written to `data/processed/manifest.json` under
`retrieval_via` and `path`. A mirror is only a transport workaround; it is not a different data
source and it never changes the published figure.

## Re-download

The official URLs are in `SOURCES` in the script. If a government host blocks the runner, pass
`--allow-mirrors` (explicit opt-in) or download the file manually into this directory. Do not edit
a PDF/CSV to make a price pass: fix the parser or leave the row out and report it.
