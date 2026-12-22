"""Private, read-only media review dashboard; no APIs, uploads or approvals.

Run: python factory/review_dashboard.py --media /private/pilots /private/sources
     --work /private/factory-output --out /private/review
Media paths are explicit. Reports and cache stay private, outside Git/web roots.
"""
import argparse
import collections
from datetime import datetime
import html
import json
import os
from pathlib import Path
import sqlite3
import statistics
import subprocess
from urllib.parse import quote

from factory import check_qa, probe, sha, write_json

VERSION = 1
SAMPLES = (.15, .32, .5, .68, .85)


def dhash(raw):
    if len(raw) != 72:
        raise ValueError("Missing or incomplete sample")
    return sum((raw[y*9+x] > raw[y*9+x+1]) << (y*8+x)
               for y in range(8) for x in range(8))


def fingerprint(path, duration):
    result = []
    for moment in SAMPLES:
        raw = subprocess.check_output([
            "ffmpeg", "-v", "error", "-ss", str(duration*moment), "-i", str(path),
            "-map", "0:v:0", "-frames:v", "1",
            "-vf", "crop=iw*0.8:ih*0.6,scale=9:8:flags=area,format=gray",
            "-threads", "1", "-f", "rawvideo", "-"], timeout=45)
        result.append(dhash(raw))
    return result


def compare(a, b):
    """Same relative times; content-review signal, not semantic deduplication."""
    if a["sha256"] == b["sha256"]:
        return "exact"
    x, y = a.get("fingerprint"), b.get("fingerprint")
    if not x or not y or len(x) != len(SAMPLES) or len(y) != len(SAMPLES):
        return None
    d = [(i ^ j).bit_count() for i, j in zip(x, y)]
    if statistics.median(d) <= 8 and sum(v <= 12 for v in d) >= 4:
        return "visual_candidate"
    return None


def inspect(path):
    result = {}
    try:
        info = probe(path)
        v = next(s for s in info["streams"] if s["codec_type"] == "video")
        result["resolution"] = f'{v["width"]}×{v["height"]}'
        duration = float(info["format"]["duration"])
        result["seconds"] = round(duration, 3)
        if duration <= 0:
            raise ValueError("Invalid duration")
        result["fingerprint"] = fingerprint(path, duration)
    except Exception as exc:
        result["scan_error"] = str(exc)[:300]
    try:
        result["qa"] = check_qa(path)
    except Exception as exc:
        result["qa"] = {"technical": "not_passed", "reason": str(exc)[:300]}
    return result


def media_files(roots):
    found = set()
    for root in roots:
        root = root.resolve()
        if not root.is_dir():
            raise ValueError(f"Media directory does not exist: {root}")
        for p in root.rglob("*.mp4"):
            if p.is_file() and p.resolve().is_relative_to(root):
                found.add(p.resolve())
    return sorted(found)


def scan(roots, old):
    cache = old.get("files", {}) if old.get("version") == VERSION else {}
    new_cache, items, reused = {}, [], 0
    for p in media_files(roots):
        key = sha(p)
        if key in new_cache or key in cache:
            result = new_cache[key] if key in new_cache else cache[key]
            reused += 1
        else:
            result = inspect(p)
        new_cache[key] = result
        items.append(dict(path=str(p), name=p.name, sha256=key, **result,
                          subtitles=p.with_suffix(".srt").is_file(),
                          content_review="pending", publication=False))
    pairs = []
    for i, a in enumerate(items):
        for b in items[i+1:]:
            kind = compare(a, b)
            if kind:
                pairs.append(dict(left=a["path"], right=b["path"], kind=kind))
    return items, pairs, {"version": VERSION, "files": new_cache}, reused


def jobs(work):
    if work is None:
        return []
    db = (work / "factory.sqlite3").resolve()
    if not db.is_file():
        raise ValueError(f"Queue database not found: {db}")
    # Read-only: never initializes or modifies production state.
    with sqlite3.connect(db.as_uri() + "?mode=ro", uri=True) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT id,day,status,attempts,error,payload FROM jobs ORDER BY day DESC,id")
        return [dict(id=r["id"], day=r["day"], status=r["status"], attempts=r["attempts"],
                     error=(r["error"] or "")[:300], demo=bool(json.loads(r["payload"])["demo"]))
                for r in rows]


def report_html(report, out):
    e = lambda x: html.escape(str(x), quote=True)
    links = lambda p: quote(os.path.relpath(p, out), safe="/")
    rows = []
    matches = collections.Counter()
    for p in report["duplicate_pairs"]:
        matches[p["left"]] += 1
        matches[p["right"]] += 1
    for item in report["media"]:
        q = item["qa"]
        rows.append(f'<tr><td><a href="{e(links(item["path"]))}">{e(item["name"])}</a>'
                    f'<small>{e(Path(item["path"]).parent.name)}</small></td>'
                    f'<td>{e(item.get("resolution","—"))}<small>{e(item.get("seconds","—"))} s</small></td>'
                    f'<td class="{"ok" if q.get("technical")=="passed" else "warn"}">{e(q.get("technical"))}'
                    f'<small>{e(q.get("reason",""))}</small></td>'
                    f'<td>{"есть" if item["subtitles"] else "нет"}</td>'
                    f'<td>{matches[item["path"]]}</td><td>Ожидает проверки</td></tr>')
    pair_rows = "".join(f'<tr><td>{e(Path(p["left"]).parent.name+"/"+Path(p["left"]).name)}</td>'
                        f'<td>{e(Path(p["right"]).parent.name+"/"+Path(p["right"]).name)}</td>'
                        f'<td>{e(p["kind"])}</td></tr>' for p in report["duplicate_pairs"])
    job_rows = "".join(f'<tr><td>{e(j["id"])}</td><td>{e(j["day"])}</td><td>{e(j["status"])}</td>'
                       f'<td>{j["attempts"]}</td><td>{"DEMO" if j["demo"] else "production"}</td>'
                       f'<td>{e(j["error"])}</td></tr>' for j in report["jobs"])
    cards = [("MP4", len(report["media"])), ("Технический тест пройден", report["technical_passed"]),
             ("Возможные пары дублей", len(report["duplicate_pairs"])), ("Повторно не анализировано", report["cache_hits"])]
    badges = "".join(f'<div class="card"><strong>{n}</strong><span>{e(label)}</span></div>' for label,n in cards)
    return f"""<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>IA Welcome — видеостудия</title><style>
*{{box-sizing:border-box}}body{{margin:0;background:#f4f4f0;color:#142a2a;font:15px system-ui,sans-serif}}main{{max-width:1280px;margin:auto;padding:32px}}h1{{font-size:30px;margin:6px 0}}h2{{margin:32px 0 12px}}p,small{{color:#536766}}small{{display:block;max-width:360px;overflow-wrap:anywhere;margin-top:5px}}.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin:24px 0}}.card{{border:1px solid #d6dfdb;background:white;border-radius:12px;padding:20px}}strong{{display:block;font-size:32px}}.table{{overflow:auto;background:white;border:1px solid #d6dfdb;border-radius:12px}}table{{border-collapse:collapse;width:100%;text-align:left}}td,th{{padding:12px;border-bottom:1px solid #e6e9e5;vertical-align:top}}th{{background:#e5efeb;font-size:13px}}a{{color:#006d65}}.ok{{color:#16673e}}.warn{{color:#9a4c13}}footer{{margin-top:30px;color:#536766}}
</style><main><p>IA WELCOME TO MOSCOW / PRIVATE REVIEW</p><h1>Контроль видеопроизводства</h1>
<p>Локальный снимок · {e(report["generated"])} · публикация отключена · платные API: 0</p>
<div class="grid">{badges}</div><h2>Видеоматериалы</h2><p>Технический тест не означает готовность к публикации. Проверка речи, прав, сюжета и утверждение остаются ручными.</p>
<div class="table"><table><thead><tr><th>Файл</th><th>Формат</th><th>QA</th><th>SRT</th><th>Совпадения</th><th>Содержание</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>
<h2>Кандидаты на визуальные дубли</h2><p>Совпадения пяти кадров или SHA-256. Не удалять автоматически: языковые версии и повторное использование сцен могут быть намеренными.</p>
<div class="table"><table><tr><th>Первое видео</th><th>Второе видео</th><th>Тип</th></tr>{pair_rows or '<tr><td colspan="3">Нет совпадений</td></tr>'}</table></div>
<h2>Очередь производства</h2><div class="table"><table><tr><th>ID</th><th>Дата</th><th>Статус</th><th>Попытки</th><th>Тип</th><th>Ошибка</th></tr>{job_rows or '<tr><td colspan="6">Нет записей. Укажите рабочую папку очереди.</td></tr>'}</table></div>
<footer>Хранить вне публичного сайта. Панель ничего не публикует и не изменяет очередь.</footer></main></html>"""


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--media", type=Path, nargs="+", required=True)
    p.add_argument("--work", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--refresh", action="store_true", help="Ignore scan cache")
    a = p.parse_args()
    out = a.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    cache_path = out/"cache.json"
    old = json.loads(cache_path.read_text()) if cache_path.exists() and not a.refresh else {}
    items, pairs, cache, reused = scan(a.media, old)
    report = dict(generated=datetime.now().astimezone().isoformat(), media=items,
                  duplicate_pairs=pairs, cache_hits=reused, jobs=jobs(a.work),
                  technical_passed=sum(x["qa"].get("technical")=="passed" for x in items),
                  paid_api_spend=0, publication_enabled=False)
    write_json(cache_path, cache)
    write_json(out/"review.json", report)
    (out/"index.html").write_text(report_html(report, out), encoding="utf-8")
    print(json.dumps({k:report[k] for k in ("technical_passed","cache_hits","paid_api_spend")} |
                     {"media":len(items),"duplicate_pairs":len(pairs),"jobs":len(report["jobs"])}))


if __name__ == "__main__":
    main()
