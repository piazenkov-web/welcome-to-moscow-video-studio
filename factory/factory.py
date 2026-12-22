"""Offline video-factory MVP: approved scenes -> QA -> manual handoff.
Run with Python 3.11+ and FFmpeg. No network or paid provider calls.
"""
import argparse
import csv
import fcntl
import hashlib
import json
import math
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
import time
from datetime import date, datetime
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

VERSION = "1.0"
BRAND = "IA Welcome to Moscow"
LOCALES = {"ru": "DejaVu Sans", "en": "DejaVu Sans",
           "ar": "Noto Sans Arabic", "zh": "Noto Sans CJK SC"}
ROLES = {"Mr. Welcome", "Mr. Billionaire", "Mr. Happy", "Miss Welcome AI"}
ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}\Z")
MOSCOW = ZoneInfo("Europe/Moscow")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2)


def write_json(path, obj):
    path = Path(path)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(dump(obj) + "\n", encoding="utf-8")
    tmp.replace(path)


def sha(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def digest(obj):
    return hashlib.sha256(dump(obj).encode()).hexdigest()


def nonempty(x):
    return isinstance(x, str) and bool(x.strip())


def safe_id(x):
    require(isinstance(x, str) and ID.fullmatch(x), f"Invalid ID: {x!r}")
    return x


def script_text(x):
    require(nonempty(x) and len(x) <= 140 and not any(c in x for c in "{}\\\r\n"),
            "Each caption must be 1–140 characters, no ASS control characters")
    return x.strip()


def reviewed(evidence):
    return isinstance(evidence, dict) and all(nonempty(evidence.get(k)) for k in ("reviewer", "reference"))


def resource(raw, root, kind, demo):
    require(isinstance(raw, dict) and raw.get("kind") == kind, f"Expected {kind} asset")
    require(nonempty(raw.get("origin")) and nonempty(raw.get("license")) and reviewed(raw.get("rights_review")),
            "Asset requires origin, license, rights review")
    require(raw.get("commercial_use") is True or (demo and raw.get("demo_only") is True),
            "Asset not cleared for commercial work")
    require(demo or not raw.get("demo_only"), "DEMO asset cannot enter production")
    p = (root / raw["path"]).resolve()
    require(p.is_relative_to(root) and p.is_file(), f"Missing or outside catalog: {p}")
    result = dict(raw, path=str(p), sha256=sha(p))
    if kind == "piper":
        cfg = Path(str(p) + ".json")
        require(cfg.is_file(), "Piper .onnx.json config missing")
        result["config_sha256"] = sha(cfg)
    return result


def registration_link(url, eid, locale):
    parts = urlsplit(url)
    require(parts.scheme == "https" and parts.hostname and not parts.username and not parts.password,
            "Confirmed registration URL must be HTTPS")
    require(not parts.fragment, "Registration URL must not have a fragment")
    utm = {"utm_source": "organic_social", "utm_medium": "video",
           "utm_campaign": "mr_billionaire", "utm_content": eid, "utm_term": locale}
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k not in utm]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query + list(utm.items())), ""))


def prepare(plan_path, catalog_path, day):
    """No mutation. Validate review/license metadata; freeze source hashes."""
    plan = json.loads(Path(plan_path).read_text(encoding="utf-8"))
    catalog_path = Path(catalog_path).resolve()
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    root = catalog_path.parent
    require(plan.get("paid_api_budget") == 0 and plan.get("publication") is False,
            "This MVP accepts only zero API budget and publication=false")
    demo = plan.get("demo") is True
    provider = plan.get("script_provider", "offline")
    require(provider in {"offline", "chatgpt_export", "gemini_export", "grok_export", "codex_export"},
            "Only local/offline script imports supported; online providers disabled")
    require(date.fromisoformat(day).isoformat() == day, "Use ISO date")
    episodes = plan.get("episodes", [])
    require(isinstance(episodes, list) and 1 <= len(episodes) <= 30, "Daily plan must contain 1–30 episodes")
    out = []
    ids, stories, dialogues = set(), set(), set()
    resolved = {}

    def get_asset(aid, kind):
        if (aid, kind) not in resolved:
            require(aid in catalog, f"Missing catalog asset: {aid}")
            resolved[aid, kind] = resource(catalog[aid], root, kind, demo)
        return resolved[aid, kind]

    for e in episodes:
        eid, story = safe_id(e["id"]), safe_id(e["story_id"])
        locale = e["locale"]
        require(locale in LOCALES, "Unsupported locale")
        require(eid not in ids and story not in stories, "Duplicate episode or story")
        require(demo or reviewed(e.get("native_review")), f"{eid}: native-language review required")
        require(demo or (reviewed(e.get("editorial_review")) and
                         isinstance(e.get("editorial_score"), (int, float)) and 90 <= e["editorial_score"] <= 100),
                f"{eid}: editorial review and score >=90 required")
        require(nonempty(e.get("title")), "Title required")
        scenes, frames, texts = [], 0, []
        for s in e.get("scenes", []):
            sec = float(s["seconds"])
            start = float(s.get("start", 0))
            require(math.isfinite(sec) and 1 <= sec <= 12 and math.isfinite(start) and start >= 0,
                    "Invalid scene duration/start")
            nframes = round(sec * 30)
            text = script_text(s["text"])
            role = s["role"]
            require(role in ROLES, "Unknown character")
            clip = get_asset(s["clip"], "video")
            require(s.get("voice_type", "audio") in {"audio", "piper"}, "Unknown voice type")
            audio = get_asset(s["voice"], "piper" if s.get("voice_type") == "piper" else "audio")
            require(demo or audio.get("locale") == locale, "Voice locale must match episode")
            require(demo or audio.get("role") == role, "Voice identity must match character")
            if audio["kind"] == "audio" and not demo:
                require(audio.get("transcript") == text, "Recorded voice must match reviewed caption")
            scenes.append(dict(clip=clip, audio=audio, frames=nframes, start=start, text=text, role=role))
            frames += nframes
            texts.append(text.casefold())
        require(450 <= frames <= 750, "Episode must be 15–25 seconds")
        dialogue_hash = digest(re.sub(r"[\W_]+", "", " ".join(texts)))
        require(dialogue_hash not in dialogues, "Repeated normalized dialogue")
        cta = e.get("cta")
        url = None
        if cta:
            require(plan.get("registration_confirmed") is True and reviewed(plan.get("registration_review")),
                    "CTA requires confirmed registration URL and reviewer")
            url = registration_link(plan.get("registration_url", ""), eid, locale)
            cta = script_text(cta)
            require(scenes[-1]["text"] == cta, "CTA must match final reviewed caption")
            require(scenes[-1]["frames"] <= 90, "CTA should occupy no more than 3 seconds")
        else:
            require(not e.get("registration_url"), "Registration link belongs to confirmed plan")
        payload = dict(version=VERSION, id=eid, story_id=story, locale=locale, title=e["title"],
                       frames=frames, scenes=scenes, demo=demo, cta=cta, url=url, provider=provider,
                       native_review=e.get("native_review"), editorial_review=e.get("editorial_review"),
                       editorial_score=e.get("editorial_score"), dialogue_hash=dialogue_hash)
        payload["fingerprint"] = digest(payload)
        out.append(payload)
        ids.add(eid); stories.add(story); dialogues.add(dialogue_hash)
    return out


class Queue:
    def __init__(self, work):
        self.work = Path(work).resolve()
        self.work.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.work / "factory.sqlite3", timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS jobs (
          id TEXT PRIMARY KEY, day TEXT NOT NULL, story_id TEXT UNIQUE NOT NULL,
          dialogue_hash TEXT UNIQUE NOT NULL, fingerprint TEXT NOT NULL, payload TEXT NOT NULL,
          status TEXT NOT NULL DEFAULT 'queued', attempts INTEGER NOT NULL DEFAULT 0,
          error TEXT, seconds REAL, output_sha TEXT, reviewer TEXT);
        CREATE TABLE IF NOT EXISTS metrics (
          episode_id TEXT NOT NULL REFERENCES jobs(id), platform TEXT NOT NULL,
          post_id TEXT NOT NULL, snapshot TEXT NOT NULL, payload TEXT NOT NULL,
          PRIMARY KEY(platform,post_id,snapshot));
        """)

    def plan(self, day, episodes):
        with self.db:
            count = self.db.execute("SELECT COUNT(*) FROM jobs WHERE day=?", (day,)).fetchone()[0]
            for e in episodes:
                old = self.db.execute("SELECT * FROM jobs WHERE id=?", (e["id"],)).fetchone()
                if old:
                    require(old["day"] == day and old["fingerprint"] == e["fingerprint"],
                            "Episode ID already exists with different revision/date")
                    continue
                require(count < 30, "Daily cap of 30 reached")
                try:
                    self.db.execute("INSERT INTO jobs(id,day,story_id,dialogue_hash,fingerprint,payload) VALUES(?,?,?,?,?,?)",
                                    (e["id"], day, e["story_id"], e["dialogue_hash"], e["fingerprint"], dump(e)))
                except sqlite3.IntegrityError as exc:
                    raise ValueError("Story or dialogue already queued on a different episode") from exc
                count += 1

    def rows(self, day):
        return list(self.db.execute("SELECT * FROM jobs WHERE day=? ORDER BY id", (day,)))

    def report(self, day):
        items = []
        for row in self.rows(day):
            e = json.loads(row["payload"])
            items.append(dict(id=row["id"], locale=e["locale"], demo=e["demo"], status=row["status"],
                              attempts=row["attempts"], error=row["error"], render_seconds=row["seconds"],
                              reviewer=row["reviewer"], sha256=row["output_sha"]))
        result = dict(day=day, timezone="Europe/Moscow", target=30, paid_api_spend=0,
                      planned=len(items), technically_passed=sum(x["status"] in {"qa_passed","approved"} for x in items),
                      production_approved=sum(x["status"] == "approved" and not x["demo"] for x in items),
                      jobs=items, publication_enabled=False)
        write_json(self.work / f"manifest-{day}.json", result)
        return result

    def lock(self):
        lock = (self.work / ".render.lock").open("a")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            lock.close()
            raise ValueError("A factory command is already running")
        return lock


def command(*args, cwd=None, input_text=None, timeout=600):
    p = subprocess.run([str(x) for x in args], cwd=cwd, input=input_text, text=True,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
    if p.returncode:
        raise RuntimeError(f"{args[0]} failed: {p.stderr[-1800:]}")
    return p.stdout, p.stderr


def probe(path):
    out, _ = command("ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", path)
    return json.loads(out)


def duration(path):
    return float(probe(path)["format"]["duration"])


def stamp(frames):
    ms = round(frames * 1000 / 30)
    return f"{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02},{ms%1000:03}"


def verify_asset(a):
    p = Path(a["path"])
    require(p.is_file() and sha(p) == a["sha256"], f"Asset changed: {p.name}")
    if a["kind"] == "piper":
        require(sha(Path(str(p) + ".json")) == a["config_sha256"], "Voice config changed")
    return p


def voice_file(a, text, cache):
    p = verify_asset(a)
    if a["kind"] == "audio":
        return p
    require(shutil.which("piper"), "Local Piper executable missing")
    engine = sha(Path(shutil.which("piper")))
    key = digest([VERSION, engine, a["sha256"], a["config_sha256"], text])
    target = cache / f"{key}.wav"
    if not target.is_file():
        temp = cache / f"{key}.tmp.wav"
        command("piper", "--model", p, "--output_file", temp, input_text=text)
        require(duration(temp) > 0, "Empty narration")
        temp.replace(target)
    return target


def check_qa(path, expected=None):
    info = probe(path)
    video = next((s for s in info["streams"] if s["codec_type"] == "video"), {})
    audio = next((s for s in info["streams"] if s["codec_type"] == "audio"), {})
    seconds = float(info["format"]["duration"])
    require((video.get("width"), video.get("height"), video.get("codec_name"),
             video.get("avg_frame_rate"), video.get("pix_fmt")) == (1080,1920,"h264","30/1","yuv420p"),
            "Incorrect video format")
    require(audio.get("codec_name") == "aac", "AAC audio required")
    require(14.98 <= seconds <= 25.15, "Duration out of bounds")
    if expected is not None:
        require(abs(seconds - expected/30) <= .15, "Duration differs from timeline")
    _, err = command("ffmpeg", "-hide_banner", "-nostats", "-xerror", "-threads", "2",
                     "-i", path, "-af", "volumedetect", "-f", "null", "-")
    m = re.search(r"max_volume: ([-\d.]+) dB", err)
    require(m and float(m.group(1)) > -50, "Silent or nearly silent audio")
    return dict(technical="passed", full_decode=True, width=1080, height=1920, fps=30,
                video="h264", audio="aac", duration_seconds=seconds,
                max_volume_db=float(m.group(1)), sha256=sha(path), human_review="pending")


def render(e, dest, cache):
    """Render a sequence of reviewed clips, with scene-local burned-in subtitles."""
    dest.mkdir(parents=True, exist_ok=True)
    cache.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="render-", dir=dest) as tmp:
        tmp = Path(tmp)
        segments, voices, captions, cursor = [], [], [], 0
        font = LOCALES[e["locale"]]
        font_size = {"ru":16, "en":16, "ar":22, "zh":18}[e["locale"]]
        for i, scene in enumerate(e["scenes"]):
            clip = verify_asset(scene["clip"])
            voice = voice_file(scene["audio"], scene["text"], cache)
            sec = scene["frames"]/30
            require(duration(clip) + .025 >= scene["start"] + sec, "Clip shorter than reviewed scene")
            length = duration(voice)
            require(.1 < length <= sec + .025, "Voice missing/too long; edit scene or approved recording")
            text = scene["text"]
            sub = f"1\n{stamp(0)} --> {stamp(scene['frames'])}\n{text}\n"
            (tmp / "caption.srt").write_text(sub, encoding="utf-8")
            captions.append(f"{i+1}\n{stamp(cursor)} --> {stamp(cursor+scene['frames'])}\n{text}\n")
            cursor += scene["frames"]
            brand = "DEMO - NOT FOR PUBLICATION" if e["demo"] else BRAND
            vf = ("scale=1080:1920:force_original_aspect_ratio=decrease,"
                  "pad=1080:1920:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30,"
                  f"subtitles=caption.srt:force_style='FontName={font},FontSize={font_size},Outline=2,Alignment=2,MarginV=72,MarginL=26,MarginR=26',"
                  f"drawtext=font='DejaVu Sans':text='{brand}':fontsize=40:fontcolor=white:box=1:boxcolor=black@0.65:x=(w-tw)/2:y=130")
            segment = f"scene-{i:03}.mp4"
            command("ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-threads", "2",
                    "-ss", scene["start"], "-i", clip, "-map", "0:v:0", "-an",
                    "-vf", vf, "-frames:v", scene["frames"], "-c:v", "libx264", "-threads", "2",
                    "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p", segment, cwd=tmp)
            segment_meta = probe(tmp/segment)
            segment_video = next(s for s in segment_meta["streams"] if s["codec_type"] == "video")
            require(int(segment_video.get("nb_frames", 0)) == scene["frames"], "Decoded clip does not cover scene")
            voice_segment = f"voice-{i:03}.wav"
            command("ffmpeg", "-v", "error", "-y", "-i", voice, "-vn",
                    "-af", f"aresample=48000,apad,alimiter=limit=0.95,atrim=end_sample={scene['frames']*1600}",
                    "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2", voice_segment, cwd=tmp)
            segments.append(segment)
            voices.append(voice_segment)
        (tmp/"concat.txt").write_text("".join(f"file '{x}'\n" for x in segments))
        (tmp/"voice-concat.txt").write_text("".join(f"file '{x}'\n" for x in voices))
        command("ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "1", "-i", "concat.txt",
                "-f", "concat", "-safe", "1", "-i", "voice-concat.txt", "-map", "0:v", "-map", "1:a",
                "-c:v", "copy", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", "video.mp4", cwd=tmp)
        qa = check_qa(tmp/"video.mp4", e["frames"])
        qa.update(demo=e["demo"], fingerprint=e["fingerprint"])
        (tmp/"captions.srt").write_text("\n".join(captions), encoding="utf-8")
        write_json(tmp/"metadata.json", dict(id=e["id"], title=e["title"], locale=e["locale"],
                    story_id=e["story_id"], brand=BRAND, registration_url=e["url"],
                    demo=e["demo"], publication=False, provider=e["provider"],
                    fingerprint=e["fingerprint"]))
        qa["sidecar_sha256"] = {name: sha(tmp/name) for name in ("captions.srt", "metadata.json")}
        write_json(tmp/"qa.json", qa)
        for name in ("video.mp4", "captions.srt", "metadata.json", "qa.json"):
            (tmp/name).replace(dest/name)
        return qa


def run_day(q, day, limit, retries):
    q.db.execute("UPDATE jobs SET status='failed', error='Interrupted run' WHERE status='running'")
    q.db.commit()
    rows = q.rows(day)
    failures = 0
    for row in [x for x in rows if x["status"] in {"queued", "failed"} and x["attempts"] < retries][:limit]:
        e = json.loads(row["payload"])
        dest = q.work/"episodes"/e["id"]
        start = time.monotonic()
        q.db.execute("UPDATE jobs SET status='running', attempts=attempts+1,error=NULL WHERE id=?", (e["id"],))
        q.db.commit()
        try:
            qa = render(e, dest, q.work/"voice-cache")
            q.db.execute("UPDATE jobs SET status='qa_passed',seconds=?,output_sha=? WHERE id=?",
                         (round(time.monotonic()-start,2),qa["sha256"],e["id"]))
        except Exception as exc:
            failures += 1
            q.db.execute("UPDATE jobs SET status='failed',error=?,seconds=? WHERE id=?",
                         (str(exc)[:2000],round(time.monotonic()-start,2),e["id"]))
        q.db.commit()
    return failures


def verify_row(q, row):
    e = json.loads(row["payload"])
    folder = q.work/"episodes"/row["id"]
    result = check_qa(folder/"video.mp4", e["frames"])
    require(result["sha256"] == row["output_sha"], "Rendered MP4 has changed")
    old = json.loads((folder/"qa.json").read_text())
    require(old["fingerprint"] == e["fingerprint"], "QA fingerprint mismatch")
    for name in ("captions.srt", "metadata.json"):
        require(old["sidecar_sha256"][name] == sha(folder/name), f"Sidecar changed: {name}")
    return result


def approve(q, eid, reviewer):
    row = q.db.execute("SELECT * FROM jobs WHERE id=?", (eid,)).fetchone()
    require(row and row["status"] == "qa_passed", "Technical QA must pass first")
    require(nonempty(reviewer), "Human reviewer identity required")
    require(not json.loads(row["payload"])["demo"], "DEMO cannot be approved")
    verify_row(q, row)
    folder = q.work/"episodes"/eid
    qa = json.loads((folder/"qa.json").read_text())
    qa.update(human_review="approved", reviewer=reviewer)
    write_json(folder/"qa.json", qa)
    q.db.execute("UPDATE jobs SET status='approved',reviewer=? WHERE id=?", (reviewer,eid))
    q.db.commit()


def import_metrics(q, path):
    """Manual CSV export from authorized platform / first-party website only.
    Store snapshots; never sum cumulative snapshots or infer unique visitors.
    """
    fields = ("views","shares","clicks","registrations","bookings","completions")
    with open(path, encoding="utf-8-sig", newline="") as f, q.db:
        for r in csv.DictReader(f):
            for k in ("episode_id","platform","post_id","snapshot","source_reference"):
                require(nonempty(r.get(k)), f"Missing metric field {k}")
            dt = datetime.fromisoformat(r["snapshot"])
            require(dt.tzinfo is not None, "Snapshot timestamp must include timezone")
            r["snapshot"] = dt.astimezone(ZoneInfo("UTC")).isoformat()
            row = q.db.execute("SELECT status,payload FROM jobs WHERE id=?", (r["episode_id"],)).fetchone()
            require(row and row["status"] == "approved" and not json.loads(row["payload"])["demo"],
                    "Metrics must belong to approved, non-DEMO episode")
            for k in fields:
                r[k] = int(r[k]) if r.get(k) else None
                require(r[k] is None or r[k] >= 0, f"Negative {k}")
            old = q.db.execute("SELECT payload FROM metrics WHERE platform=? AND post_id=? AND snapshot=?",
                               (r["platform"],r["post_id"],r["snapshot"])).fetchone()
            require(not old or old["payload"] == dump(r), "Conflicting snapshot")
            prior = q.db.execute("SELECT episode_id FROM metrics WHERE platform=? AND post_id=? LIMIT 1",
                                 (r["platform"],r["post_id"])).fetchone()
            require(not prior or prior["episode_id"] == r["episode_id"], "Post already linked elsewhere")
            q.db.execute("INSERT OR IGNORE INTO metrics VALUES(?,?,?,?,?)",
                         (r["episode_id"],r["platform"],r["post_id"],r["snapshot"],dump(r)))


def metrics_report(q):
    rows = q.db.execute("""SELECT payload FROM metrics m WHERE snapshot =
        (SELECT MAX(n.snapshot) FROM metrics n WHERE n.platform=m.platform AND n.post_id=m.post_id)
        ORDER BY platform,post_id""")
    return {"latest_per_post": [json.loads(r["payload"]) for r in rows],
            "note": "Cumulative platform snapshots, not deduplicated cross-platform totals."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["plan","dry-run","render","resume","daily","qa","report",
                                        "approve","analytics-import","analytics-report"])
    parser.add_argument("--work", type=Path, default=Path("output/factory"))
    parser.add_argument("--date", default=datetime.now(MOSCOW).date().isoformat())
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--catalog", type=Path)
    parser.add_argument("--limit", type=int, default=30)
    parser.add_argument("--retries", type=int, default=3)
    parser.add_argument("--episode")
    parser.add_argument("--reviewer")
    parser.add_argument("--csv", type=Path)
    args = parser.parse_args()
    require(date.fromisoformat(args.date).isoformat() == args.date, "Use ISO date")
    require(1 <= args.limit <= 30 and 1 <= args.retries <= 5, "Invalid limit/retries")
    if args.mode in {"plan","dry-run","daily"}:
        require(args.plan and args.catalog, "--plan and --catalog required")
        episodes = prepare(args.plan,args.catalog,args.date)
        if args.mode == "dry-run":
            print(dump({"date": args.date, "episodes": len(episodes), "publication": False,
                        "ids":[x["id"] for x in episodes], "paid_api_spend":0}))
            return
    q = Queue(args.work)
    with q.lock():
        if args.mode in {"plan","daily"}:
            q.plan(args.date, episodes)
        failed = 0
        if args.mode in {"daily","render","resume"}:
            failed = run_day(q,args.date,args.limit,args.retries)
        if args.mode == "approve":
            approve(q,safe_id(args.episode),args.reviewer)
        if args.mode == "qa":
            for row in q.rows(args.date):
                if row["status"] in {"qa_passed","approved"}:
                    try:
                        verify_row(q,row)
                    except Exception as exc:
                        q.db.execute("UPDATE jobs SET status='failed',reviewer=NULL,error=? WHERE id=?",
                                     (str(exc)[:2000],row["id"]))
                        q.db.commit()
                        failed += 1
        if args.mode == "analytics-import":
            require(args.csv, "--csv required")
            import_metrics(q,args.csv)
        if args.mode in {"analytics-import","analytics-report"}:
            print(dump(metrics_report(q)))
        else:
            print(dump(q.report(args.date)))
        if args.mode in {"daily","render","resume","qa"} and any(r["status"]=="failed" for r in q.rows(args.date)):
            failed += 1
        if failed:
            raise SystemExit(1)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError, RuntimeError, sqlite3.Error) as exc:
        raise SystemExit(str(exc))
