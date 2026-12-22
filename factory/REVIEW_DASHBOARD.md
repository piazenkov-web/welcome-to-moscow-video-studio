# Private review dashboard — Issue #2

Run from the repository root with Python 3.11+ and the same FFmpeg/ffprobe used by the factory.

```bash
python factory/review_dashboard.py --media /srv/welcome-media/original-clips /srv/welcome-media/pilots \
  --out /srv/welcome-private/review
# For live factory queue snapshots, add --work /srv/welcome-output
# Use --refresh to invalidate cached scans (e.g. FFmpeg update).
python -m unittest discover -s factory/tests -v
```

Open the generated `index.html` on the same host/filesystem; relative links point
to original MP4 files. Keep the report, media and cache private, not in a public
web root. The optional SQLite queue is read-only. No API, publication, upload,
automatic approval, deletion, or media generation. The owner performs approval
through the existing factory command after viewing the exact output.

The scanner reads each file's SHA-256; on the first scan it samples five
normalized central frames and computes a 64-bit difference hash per frame,
then runs the existing production technical gate. The cached result is reused
for unchanged bytes. On transient tool failure, use --refresh after recovery.
Exact SHA-256 matches and pairs with similar frame hashes are review candidates.
The comparison is approximate, not semantic: cropping, scene order, editing,
subtitle overlays and different timing can cause missed matches or false
positives. Language variants may intentionally share visuals. No candidate is
automatically rejected. Source and short draft video files are expected to fail
the final-output QA format gate. Passing technical QA does not confirm rights,
natural speech, humor, caption accuracy or publication readiness.

## Verified local run (2026-12-23)

- 24 existing files scanned: six original clips, 12 silent drafts, six narrated English previews.
- All 24 yielded five sample hashes, without scan errors.
- Six 1080x1920/30fps H.264/AAC previews passed the existing full-decode and audio QA; 18 sources/drafts did not pass the final output gate.
- 13 visual-match candidate pairs, all within the 12 earlier multilingual drafts; no exact SHA-256 pairs.
- Second pass reused all 24 cached analyses (~0.14 s in the test environment), no repeat decoding or rendering.
- Read-only queue snapshot: four DEMO jobs, excluded from production approval.
- 18 unit tests passed (including 3 new dashboard tests).
- API spend zero, publication disabled. Server deployment and human review are not complete.
