"""Generate and validate 4 explicitly synthetic DEMO videos. No user assets."""
import argparse
import json
import subprocess
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import factory as f

p=argparse.ArgumentParser()
p.add_argument("directory",type=Path)
a=p.parse_args()
root=a.directory.resolve()
root.mkdir(parents=True,exist_ok=True)
review={"reviewer":"DEMO test fixture","reference":"synthetic FFmpeg source"}
catalog={}
episodes=[]
lines=[
    ("ru", "Это проверка русских субтитров", "Монтаж и контроль качества"),
    ("en", "This is an English caption test", "Check the audio and the video"),
    ("ar", "هذا اختبار للترجمة العربية", "التحقق من الصوت والصورة"),
    ("zh", "这是中文字幕测试", "检查声音和画面"),
]
colors=["0x263953","0x35675c","0x5a3752","0x695b32"]
for i,(locale,first,second) in enumerate(lines):
    for name,kind,cmd in [
        (f"clip{i}.mp4","video",["-f","lavfi","-i",f"color={colors[i]}:size=640x360:rate=30:duration=8",
            "-c:v","libx264","-threads","2","-pix_fmt","yuv420p"]),
        (f"tone{i}.wav","audio",["-f","lavfi","-i",f"sine=frequency={330+110*i}:duration=2:sample_rate=48000"])]:
        subprocess.run(["ffmpeg","-v","error","-y",*cmd,str(root/name)],check=True)
        catalog[name]=dict(kind=kind,path=name,origin="FFmpeg synthetic source",
            license="generated test fixture; no publication",rights_review=review,commercial_use=False,demo_only=True)
    episodes.append(dict(id=f"demo-{locale}",story_id=f"demo-story-{locale}",title=f"DEMO {locale}",locale=locale,
        scenes=[dict(clip=f"clip{i}.mp4",voice=f"tone{i}.wav",role="Mr. Welcome",seconds=8,text=first),
                dict(clip=f"clip{i}.mp4",voice=f"tone{i}.wav",role="Miss Welcome AI",seconds=7,text=second)]))
f.write_json(root/"plan.json",dict(demo=True,paid_api_budget=0,publication=False,episodes=episodes))
f.write_json(root/"catalog.json",catalog)
cli=Path(f.__file__)
cmd=[sys.executable,str(cli)]
opts=["--work",str(root/"work"),"--date","2026-12-22"]
inputs=["--plan",str(root/"plan.json"),"--catalog",str(root/"catalog.json")]
subprocess.run([*cmd,"dry-run",*opts,*inputs],check=True)
assert not (root/"work").exists(), "dry-run wrote state"
subprocess.run([*cmd,"daily",*opts,*inputs],check=True)
manifest=json.loads((root/"work"/"manifest-2026-12-22.json").read_text())
assert manifest["technically_passed"]==4 and manifest["production_approved"]==0
before={r["id"]:r["attempts"] for r in manifest["jobs"]}
subprocess.run([*cmd,"daily",*opts,*inputs],check=True)
manifest=json.loads((root/"work"/"manifest-2026-12-22.json").read_text())
assert before=={r["id"]:r["attempts"] for r in manifest["jobs"]}, "re-run rendered again"
subprocess.run([*cmd,"qa",*opts],check=True)
print("PASS: 4 synthetic DEMO MP4; no paid API; repeat skipped; full decode.")
