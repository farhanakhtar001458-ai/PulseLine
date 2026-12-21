# Report OCR pipeline — why the upload is asynchronous

**Symptom this fixes:** on the production build a patient uploaded
`Screenshot_20261221-113308.jpg` on `/app/reports`, saw *"PulseLine's backend is starting up or
temporarily unavailable. Please retry in a few seconds."*, retried, and ended up with two
identical reports whose detail read `uploaded · engine —`.

## What actually happened

1. `POST /reports/upload` used to do two things in one request: `save_upload()` committed the
   row (`status=uploaded`) **and** `process_report()` ran the OCR engine.
2. A photo of a lab report is a full-page OCR job. On the Render instance the browser reached
   the proxy's response limit / the instance was restarted, so Vercel answered with a 502 HTML
   page. `web/lib/api.ts` translates that into the message above.
3. The row was already committed, so the retry created a second row — and because the request
   died before `process_report()` finished, both rows stayed `uploaded` with no extraction,
   which the UI shows as `engine —`.

The message itself was correct and honest; the request just did too much work before answering.

## What the code does now

```
POST /reports/upload
  ├── save_upload()             → medical_reports row + report_files bytes (committed)
  ├── status = processing, 201  → the browser is answered in milliseconds
  └── BackgroundTasks           → process_report_task(report_id, language)
                                    └── own SessionLocal, one OCR at a time (_PROCESSING_LOCK)
GET /reports/{id}               → status + extraction (the client polls every ~3 s)
POST /reports/{id}/process      → read the stored file again (202)
```

* `web/app/app/reports/page.tsx` polls `GET /reports/{id}` until the status is terminal, keeps
  the file input disabled while reading (so the same file cannot be submitted twice), and offers
  **Read the file again** when nothing could be read.
* A 502 during the upload no longer asks for the file again blindly: the page refreshes the list
  first, because the bytes may already be stored.
* A `processing` row older than 180 s (`STALE_PROCESSING_SECONDS`) is reported as
  `needs_manual_text`. A restart can never leave a patient watching a permanent spinner.
* Large images are downscaled to `MAX_OCR_SIDE = 1600` px before the engine runs
  (`ocr_service._downscale_for_ocr`), which cuts both time and memory.

## Measured in this session

Local API (`uvicorn`, SQLite, RapidOCR PP-OCR v4), 2400×3200 PNG of a printed lab report:

| Step | Before (OCR inside the request) | After |
| --- | --- | --- |
| Upload response | waits for the whole OCR run | **16 ms** (201, `status=processing`) |
| OCR finish | same request | ~3 s later, picked up by polling |
| OCR on the full frame vs 1600 px | 5.10 s | **1.00 s** (same boxes detected) |

Result after polling: `processed`, engine `rapidocr_onnx_ppocr_v4`, 4 values parsed
(HbA1c 7.2 %, Hemoglobin 13.4 g/dL, Fasting Sugar 118 mg/dL, Platelets 210 /µL).

## What this does not fix

* OCR quality itself: blur, handwriting and unusual layouts still fall back to manual entry.
* The free Render instance still sleeps. The first request of the day can still 502 on the list
  call; the client retries GETs three times, and the upload now has nothing slow left to lose.
* BackgroundTasks run in the API process: a restart mid-read loses the job (the row is reported
  as `needs_manual_text`, and **Read the file again** re-queues it). A real queue (RQ/Celery) is
  the next step if uploads grow.
