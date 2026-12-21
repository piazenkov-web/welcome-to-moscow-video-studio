import argparse, json, subprocess, shutil
from pathlib import Path

def run(*args):
    subprocess.run([str(x) for x in args], check=True)

def probe(path):
    return json.loads(subprocess.check_output(["ffprobe","-v","error","-show_streams","-show_format","-of","json",str(path)]))

def stamp(t):
    ms=round(t*1000)
    return f"{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02},{ms%1000:03}"

def main():
    p=argparse.ArgumentParser()
    p.add_argument("stage",choices=["transcribe","render"])
    p.add_argument("--input",type=Path,default=Path("input/VID-20261221-WA0001(1).mp4"))
    p.add_argument("--voice-model",type=Path)
    p.add_argument("--music",type=Path)
    a=p.parse_args()
    for tool in ("ffmpeg","ffprobe"):
        if not shutil.which(tool): p.error(f"Missing {tool}")
    if not a.input.is_file(): p.error("Missing source video")
    out=Path("output"); out.mkdir(exist_ok=True)
    meta=probe(a.input); duration=float(meta["format"]["duration"])
    if a.stage=="transcribe":
        from faster_whisper import WhisperModel
        model=WhisperModel("small",device="cpu",compute_type="int8")
        segments,info=model.transcribe(str(a.input),vad_filter=True)
        rows=[dict(start=s.start,end=s.end,text=s.text.strip()) for s in segments]
        (out/"transcript.json").write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding="utf-8")
        print("Review transcript and save corrected Russian segments as output/approved.json")
        return
    approved=out/"approved.json"
    if not approved.is_file(): p.error("Review transcript first; approved.json required")
    rows=json.loads(approved.read_text(encoding="utf-8"))
    prev=0
    for row in rows:
        if not (prev<=row["start"]<row["end"]<=duration+0.05) or not row["text"].strip(): p.error("Invalid segment")
        prev=row["end"]
    srt=out/"captions.srt"
    srt.write_text("\n\n".join(f'{i}\n{stamp(r["start"])} --> {stamp(r["end"])}\n{r["text"]}' for i,r in enumerate(rows,1))+"\n",encoding="utf-8")
    inputs=["-i",str(a.input)]
    filters=[]
    audio=[]
    if a.voice_model:
        if not a.voice_model.is_file(): p.error("Missing Piper model")
        for i,row in enumerate(rows):
            wav=out/f"voice_{i}.wav"
            subprocess.run(["piper","--model",str(a.voice_model),"--output_file",str(wav)],input=row["text"],text=True,check=True)
            length=float(probe(wav)["format"]["duration"])
            slot=row["end"]-row["start"]
            if length>slot*2: p.error("Voice too long: shorten approved text")
            tempo=max(1,length/slot)
            inputs+=["-i",str(wav)]
            filters.append(f"[{i+1}:a]atempo={tempo},adelay={round(row['start']*1000)}:all=1[v{i}]")
            audio.append(f"[v{i}]")
    elif any(s["codec_type"]=="audio" for s in meta["streams"]):
        audio.append("[0:a]")
    if a.music:
        idx=len(inputs)//2
        inputs+=["-i",str(a.music)]
        filters.append(f"[{idx}:a]volume=0.12[music]")
        audio.append("[music]")
    if audio:
        filters.append("".join(audio)+f"amix=inputs={len(audio)}:duration=longest:normalize=0,apad,alimiter=limit=0.95[a]")
    vf="scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30,subtitles=output/captions.srt:force_style='FontName=DejaVu Sans,FontSize=18,Outline=2,MarginV=65',drawtext=font='DejaVu Sans':text='IA Welcome to Moscow':fontsize=44:fontcolor=white:box=1:boxcolor=black@0.6:x=(w-tw)/2:y=100,drawtext=font='DejaVu Sans':text='Бронируйте с комфортом!':fontsize=48:fontcolor=white:box=1:boxcolor=black@0.7:x=(w-tw)/2:y=h-320:enable='gte(t,{} )'".format(max(0,duration-3))
    target=out/"IA_Welcome_to_Moscow_FINAL_RU.mp4"
    cmd=["ffmpeg","-y",*inputs,"-map","0:v:0","-vf",vf]
    if filters: cmd+=["-filter_complex",";".join(filters),"-map","[a]","-c:a","aac","-b:a","192k"]
    else: p.error("No audio source; provide voice model or music")
    run(*cmd,"-t",str(duration),"-c:v","libx264","-pix_fmt","yuv420p","-movflags","+faststart",target)
    result=probe(target)
    video=next(s for s in result["streams"] if s["codec_type"]=="video")
    assert (video["width"],video["height"],video["codec_name"],video["avg_frame_rate"])==(1080,1920,"h264","30/1")
    assert any(s["codec_type"]=="audio" and s["codec_name"]=="aac" for s in result["streams"])
    run("ffmpeg","-v","error","-xerror","-i",target,"-f","null","-")
    (out/"qa.json").write_text(json.dumps({"technical":"passed","human_review":"pending","probe":result},ensure_ascii=False,indent=2),encoding="utf-8")

if __name__=="__main__":
    main()
