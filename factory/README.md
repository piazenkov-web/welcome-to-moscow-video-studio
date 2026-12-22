# IA Welcome to Moscow — local international video factory (Issue #2)

This module is separate from the existing `studio.py` / Issue #1. It does not publish or call an API. Budget is hard-coded to zero; input must explicitly set budget=0 and publication=false. The channel accounts and actual candidate content stay with the owner. Use only material with documented commercial rights.

## Design

1. **Write**: use ChatGPT / Codex / Gemini / Grok in their legitimately available interfaces, in batches, export JSON once, or write offline. `script_provider` is an attribution field accepting `offline`, `chatgpt_export`, `codex_export`, `gemini_export`, `grok_export`. These are **offline import labels**, not live API integrations. Authentication/subscription is not interchangeable with API access. No browser scraping or account automation.
2. **Editorial / production**: keep independent `story_id` across locales; 8 ru + 8 en + 7 ar + 7 zh is a provisional comedy allocation, not measured demand. The Comedy Bible's 80/15/5 is the editorial direction. Issue #2's original mixed-content quotas and 10×3 variants are not silently changed: use them for a separate editorial batch after owner reconciliation. Native and editorial reviewers approve each script (score at least 90/100 from the human review rubric); score is not a forecast of views. For brand characters use only the four named roles. Do not equate nationality with tastes; no caricatures or unlicensed celebrity impersonations.
3. **Assets**: one media catalog, provenance, applicable license, commercial-use clearance and reviewer/reference. Keep raw media/model files outside Git. Build reusable reaction clips and scenes from the owner's footage or original approved Blender/ComfyUI assets (separate authoring pipeline, not implemented here). Each scene references an existing clip, precise start, duration and separately recorded speech or a local Piper ONNX voice. Review pronunciation and role/locale. A voice license must cover the model and resulting use; code license alone is not sufficient. No fabricated apartment conditions or current prices.
4. **Queue**: single host, SQLite and an OS file lock. Atomic planning, identity/story/normalized dialogue uniqueness, asset SHA-256 snapshots, 30/day cap (Europe/Moscow), retries (max 3 default), idempotent same-day replay, generation cache for unchanged local Piper model/config/text. Each scene is decoded and normalized once per rendering; video-only segments are concatenated without re-encoding; all voiced PCM is joined before AAC encoding. FFmpeg never creates replacement source footage in production. Arbitrary command strings are not accepted. The catalog is trusted operator input; review references are evidence pointers, not cryptographic proof of a human review. Exact-text duplicate detection is not semantic similarity; editorial review still required.
5. **Output**: `output/factory/episodes/<id>/{video.mp4,captions.srt,metadata.json,qa.json}` and `manifest-YYYY-MM-DD.json`. 1080×1920, 30 fps, H.264/AAC, 15–25 seconds, padded rather than stretched, safe-margin burned captions + SRT, locale font choices, text brand overlay (approved graphic logo still needed). The script requires audio duration to fit each caption; no artificial speech stretching. Optional registration CTA only with verified HTTPS destination and reviewer, final <=3 s slot, unique UTM. Content is staged for technical QA; human approval is separate and DEMO is barred from approval. No music is automatically added; no platform or OAuth adapter is active.
6. **Analytics**: manual CSV snapshots from authorized exports only; report latest cumulative row per platform/post, never sum overlapping snapshots or invent user counts. Connect actual platform/first-party identity and attribution after authorization. Track completion, shares, click, registrations and bookings; retention, reach, rewatches, brand recall, unique registrations and bookings require real data/survey instruments. No actual metrics are filled automatically.

## Run locally (Linux, Python 3.11+, FFmpeg/ffprobe with libass/drawtext; Noto Arabic/CJK + DejaVu)

From repo root. Python queue and renderer use standard library only. Piper is optional (see existing requirements.txt); install a reviewed local model with its accompanying .onnx.json configuration. Alternatively use pre-recorded licensed audio clips with matching transcript in catalog. Arabic/Chinese model availability and natural speech must be checked before approval.

```bash
python -m unittest discover -s factory/tests -v
python factory/tests/smoke.py /tmp/welcome-smoke-new
# copy example files to a private media directory and supply the actual assets,
# verified reviews, license evidence and distinct story IDs. Examples are not approved.
python factory/factory.py dry-run --plan /srv/welcome-media/plan.json --catalog /srv/welcome-media/catalog.json
python factory/factory.py daily --plan /srv/welcome-media/plan.json --catalog /srv/welcome-media/catalog.json --work /srv/welcome-output
python factory/factory.py resume --work /srv/welcome-output --limit 3
python factory/factory.py qa --work /srv/welcome-output
python factory/factory.py report --work /srv/welcome-output
# after watching the exact file and checking content, rights, brand, native speech/captions:
python factory/factory.py approve --work /srv/welcome-output --episode UNIQUE_ID --reviewer 'actual reviewer'
python factory/factory.py analytics-import --work /srv/welcome-output --csv /srv/authorized-metrics.csv
python factory/factory.py analytics-report --work /srv/welcome-output
```

All commands may take `--date YYYY-MM-DD` (defaults to current Moscow date). `dry-run` does not create database/output. `plan` enqueues without rendering, `render` and `resume` process queued or failed jobs (up to limit, one attempt per invocation). Failed jobs remain failed after retry limit. If asset or reviewed script changes before rendering, re-review; a job ID is immutable. New revision needs a new, truly distinct story ID; editing the active revision/reset management is a future task. Do not delete the database to bypass duplicate detection. `qa` detects changed output and checks full decode, resolution/codecs/fps/duration and approximate audio audibility; it cannot judge comedy/rights/voice naturalness/word accuracy. Human approval checks output SHA again and checks sidecar hashes. No approval or rendering is scheduled automatically.

## Docker / two-server rollout

```bash
docker build -f factory/Dockerfile -t welcome-video-factory .
docker run --rm --network none \
  -v /srv/welcome-media:/media:ro -v /srv/welcome-output:/work \
  welcome-video-factory dry-run --plan /media/plan.json --catalog /media/catalog.json --work /work
# with reviewed input, repeat dry-run as daily; --limit 3 on the first operator run
```

The Dockerfile is separate; existing Dockerfile for Issue #1 untouched. This image has no Piper by design; pre-recorded audio works. For local TTS install vetted Piper and voices in a separate reviewed derivative image or host. The build downloads base image/packages; runtime has network disabled. Docker build and production host not yet verified.

Initially use one renderer with one SQLite database (not shared over NFS). On the second server keep encrypted backups/approved-media copies, or a separately partitioned batch with disjoint story IDs and a central review/export ledger. Don't run two independent copies against the same SQLite DB. Multi-worker production requires a central transactional scheduler (e.g. PostgreSQL), asset blob storage, leased jobs and shared deduplication. Never transfer videos containing personal data or guest information without authorization. Set disk retention and backups. Actual CPU/GPU, disk, host access, deployment and scheduling not yet verified. After acceptance, trigger daily at 02:00 Moscow using a host scheduler running in Europe/Moscow; use explicit daily review-approved input; call report for failed jobs. 30 files/day is not a permission to publish 30 posts to one account.

## Examples and gates

`plan.example.json` and `catalog.example.json` intentionally contain incomplete reviews and nonexistent paths so real rendering fails closed. Update only after obtaining cleared material and independent story reviews. In catalog each path is relative to the catalog directory; each audio asset must state locale, role and exact transcript. For Piper set `kind:piper`, `voice_type:piper` on scene, role/locale, .onnx and adjacent .onnx.json; recording example uses kind audio. The planned caption is the full spoken line; for multi-line content split into separate scenes. Fonts must be visually verified; clip timing must allow speech and comedic pauses. Repeating a three-second CTA on all scenes is not permitted.

Metrics CSV columns:
`episode_id,platform,post_id,snapshot,source_reference,views,shares,clicks,registrations,bookings,completions`.
Use timezone-aware ISO snapshots. Blank metric means unknown. The system stores no guest PII and cannot infer unique outcomes. Export per-post platform data from authorized account and join with first-party aggregate campaign data using unique UTM IDs.

## Acceptance and next work

- Existing 12 pilots: archive audited separately; see `PILOT_AUDIT.json`. They are silent 8-second 720×1280 concepts, not final approved videos.
- The smoke runner uses synthetic colors and sine tones to exercise four locales. **DEMO, not finished advertising, not narration, no production approval.** It checks repeat-skip, real FFmpeg rendering and full decoding.
- Need: approved original scene and character library, logo, four verified commercial speech voices/recordings, reviewed distinct scripts, registration URL, consent/preferences for publication, server access.
- Need: content-aware semantic deduplication and punchline/voice QA; hard technical gate is not proof of shareability.
- Need: stable 3 real approved originals, then 10, then 30 unique approved outputs on each of three real consecutive days; do not mark those milestones complete based on demos. Publication and external statistical integrations stay off.
