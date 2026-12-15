# Milestone 7C — Advanced recognition, routing and extraction accuracy

Date: 2026-12-15 (Asia/Calcutta)

## Implemented

- Persisted per-page historical-document quality assessment.
- Measured dimensions/pixels, Laplacian sharpness, contrast, brightness, Hough-line skew, uneven illumination, MAD noise, border pixels, ink/degradation heuristics and bleed-through heuristic.
- Explicit unknown handwriting/layout state when reliable classification data is unavailable.
- Six configurable preprocessing profiles: clean printed, degraded printed, historical handwritten, low contrast, uneven illumination and structured register.
- Existing preprocessing variants remain preserved and the OCR default variant is selected from the profile.
- Profile-aware recognition routing and manual engine selection retained.
- Recognition disagreement/comparison service preserving all usable engine alternatives.
- Persisted recognition comparison JSON.
- Extraction validation summaries persisted on extraction records.
- Frontend quality panel, profile selector, recognition alternative details and extraction validation summary.
- CER, WER and field-level precision/recall/F1 evaluation functions with explicit verified-ground-truth gating.
- Reproducible 10-document real benchmark runner, initially executing the nine eligible existing documents.

## Hardware

- Intel Xeon E5-2678 v3
- 12 cores / 24 logical processors
- Approximately 16 GB RAM
- NVIDIA Quadro P400, 2 GB VRAM

## Migration

- `1a2b3c4d5e6f_page_quality.py` adds page quality and preprocessing profile fields.
- `2b3c4d5e6f7a_recognition_validation.py` adds persisted recognition comparison and extraction validation JSON.
- Alembic current/head: `2b3c4d5e6f7a`.
- Changes are additive; existing rows remain accessible.

## Real processing benchmark

Ran `backend/benchmark_7c_real.py` against existing persisted documents. No model or dataset was downloaded.

| Metric | Result |
|---|---:|
| Eligible documents | 9 |
| Total elapsed | 627.369 s |
| Quality assessment | 392.539 s |
| Recognition | 63.281 s |
| Extraction | 171.442 s |
| Recognition texts returned | 9 |
| Failures | 0 |
| Final process RSS | 112.1 MB |
| Verified accuracy | Not measured |

The available historical ground truth is partial or unverified. Character/word/field accuracy is therefore not claimed.

## Verification

- Backend: **41 passed**, one existing Starlette/httpx deprecation warning.
- Frontend Vitest: **6 passed**.
- Frontend TypeScript: passed.
- Frontend production build: passed.
- Backend compileall: passed.
- Alembic current/head: `2b3c4d5e6f7a`.

## Remaining limitations

- No verified multilingual field ground truth is available locally.
- Mixed-language region identification is not yet implemented.
- Historical handwriting classification remains unknown rather than inferred.
- Layout and table classification remains heuristic/experimental.
- Kraken, TrOCR and additional pretrained models were not introduced; existing working engines remain primary.
- 25/50/100/250/500 real OCR benchmarks remain approval-gated.
- GPU execution and VRAM accuracy have not been claimed.
- Page quality and route recommendations require representative controlled evaluation before production defaults change.

## Changed files

- Document-page models/schema and two additive migrations.
- Quality assessment service and pages API.
- Profile-aware preprocessing and recognition routing.
- Recognition comparison service and persisted comparison fields.
- Extraction validation summary persistence.
- Evaluation metrics service.
- Document and verification frontend panels.
- Real 9-document benchmark and focused tests.

## Recommended next milestone

Create a manually verified, licensed ground-truth corpus first. Then run controlled engine/preprocessing comparisons and calibrated field metrics before changing production recognition defaults.
