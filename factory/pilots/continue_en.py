"""Edit three additional owner-supplied source clips with offline US English Flite.
Requires FFmpeg (libflite/libass/libx264), ffprobe and DejaVu Sans. No API/publish.
Visuals come from three additional owner-supplied original Gemini clips, not new generation.
New fictional dialogue, not a transcription; intended for private review.
"""
import argparse, json, pathlib, subprocess, tempfile, wave, hashlib, textwrap
P=pathlib.Path
EPISODES=[
 ("04","SMART OFFICE","gemini_generated_video (2).mp4",
   [("Mr. Welcome","rms","Miss Welcome, turn my apartment into an office."),
    ("Miss Welcome AI","slt","Certainly. Where shall I put your desk?"),
    ("Mr. Welcome","rms","Right next to that beautiful view."),
    ("Miss Welcome AI","slt","Done. Productivity has fallen to zero.")],(2.85,9.7,"crop=450:440:185:85")),
 ("05","THE VIP TOUR","gemini_generated_video (8).mp4",
   [("Mr. Welcome","rms","Would you like a quick tour of the penthouse?"),
    ("Guest","awb","Of course. How long will it take?"),
    ("Mr. Welcome","rms","About ten minutes."),
    ("Guest","awb","Excellent. I have canceled my gym membership.")],(0,9.5,"crop=720:570:0:325")),
 ("06","THE COFFEE TAX","gemini_generated_video (9).mp4",
   [("Mr. Welcome","rms","Who put a tax on my morning coffee?"),
    ("Mr. Happy","awb","Not me. I only collect biscuits."),
    ("Mr. Billionaire","kal16","It is my new luxury tax."),
    ("Mr. Welcome","rms","But this is my coffee!"),
    ("Mr. Billionaire","kal16","Exactly. No discounts for staff.")],(0,7.2,"crop=720:690:0:300")),
]
def run(*a, cwd=None):
    return subprocess.check_output(list(map(str,a)),stderr=subprocess.STDOUT,cwd=cwd)
def probe(p):
    return json.loads(run("ffprobe","-v","error","-show_streams","-show_format","-of","json",p))
def stamp(t,ass=False):
    n=round(t*(100 if ass else 1000))
    k=100 if ass else 1000
    return f"{n//(3600*k):02d}:{n//(60*k)%60:02d}:{n//k%60:02d}{'.' if ass else ','}{n%k:0{2 if ass else 3}d}"
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def render(src_dir,out,episode):
    no,title,source,lines,shot=episode
    src=src_dir/source
    assert src.is_file(),src
    base=f"IA_Welcome_Billionaire_EN_{no}"
    dest=out/(base+".mp4")
    with tempfile.TemporaryDirectory() as d:
        d=P(d)
        # 48k stereo PCM stitched at the same sample offsets as the subtitle events.
        timeline=[]; pcm=bytearray(); rate=48000
        def pause(seconds):
            pcm.extend(bytes(round(seconds*rate)*4))
        pause(.18)
        for i,(role,voice,line) in enumerate(lines):
            (d/"line.txt").write_text(line)
            run("ffmpeg","-v","error","-y","-f","lavfi","-i",
                f"flite=textfile=line.txt:v={voice}","-af","loudnorm=I=-18:LRA=7:TP=-2",
                "-ar","48000","-ac","2","-c:a","pcm_s16le",d/"voice.wav",cwd=d)
            with wave.open(str(d/"voice.wav"),"rb") as w:
                start=len(pcm)/(rate*4); pcm.extend(w.readframes(w.getnframes()))
                end=len(pcm)/(rate*4)
            timeline.append((start,end,role,line)); pause(.45 if i<len(lines)-1 else .65)
        total=max(15,round((len(pcm)/(rate*4)+.8)*30)/30)
        assert total<=25
        pause(total-len(pcm)/(rate*4))
        with wave.open(str(d/"narration.wav"),"wb") as w:
            w.setparams((2,2,rate,0,"NONE","not compressed")); w.writeframes(pcm)
        srt="\n\n".join(f"{i}\n{stamp(a)} --> {stamp(b)}\n{role}: {line}" for i,(a,b,role,line) in enumerate(timeline,1))
        (out/(base+".srt")).write_text(srt+"\n",encoding="utf-8")
        ass="""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Title,DejaVu Sans,64,&H00FFFFFF,&H00FFFFFF,&H001F1B12,&H00000000,-1,0,0,0,100,100,0,0,1,1,0,8,70,70,0,1
Style: Series,DejaVu Sans,34,&H00A2D6FF,&H00FFFFFF,&H001F1B12,&H00000000,-1,0,0,0,100,100,1,0,1,0,0,8,70,70,0,1
Style: Speaker,DejaVu Sans,38,&H00A2D6FF,&H00FFFFFF,&H001F1B12,&H00000000,-1,0,0,0,100,100,0,0,1,0,0,8,80,80,0,1
Style: Captions,DejaVu Sans,58,&H00FFFFFF,&H00FFFFFF,&H001F1B12,&H00000000,-1,0,0,0,100,100,0,0,1,2,0,8,80,80,0,1
Style: Footer,DejaVu Sans,30,&H00CAD2DC,&H00FFFFFF,&H001F1B12,&H00000000,0,0,0,0,100,100,0,0,1,0,0,8,70,70,0,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
        def event(a,b,style,y,txt):
            return f"Dialogue: 0,{stamp(a,True)},{stamp(b,True)},{style},,0,0,0,,{{\\pos(540,{y})}}{txt}\n"
        ass+=event(0,total,"Series",115,"MR. BILLIONAIRE VS. THE WORLD")
        ass+=event(0,total,"Title",190,title)
        ass+=event(0,total,"Footer",1720,"IA Welcome to Moscow")
        ass+=event(0,total,"Footer",1780,"Fictional comedy • preview")
        for a,b,role,line in timeline:
            ass+=event(a,b,"Speaker",1390,role.upper())
            ass+=event(a,b,"Captions",1455,r"\N".join(textwrap.wrap(line,width=30)))
        ass+=event(timeline[-1][1]+.3,total,"Captions",1455,"FOLLOW THE SHOW")
        (d/"captions.ass").write_text(ass)
        # Crop pre-existing advertising and keep original shot proportions.
        start,end,crop=shot
        speed=min(2.6,total/(end-start))
        vf=(f"trim=start={start}:end={end},setpts=(PTS-STARTPTS)*{speed},"
            +crop+",fps=30,scale=1080:-2,pad=1080:1920:0:300:color=0x121b2b,"
            "setsar=1,tpad=stop_mode=clone:stop_duration=10,ass=captions.ass")
        run("ffmpeg","-v","error","-y","-threads","2","-i",src,"-i",d/"narration.wav",
            "-map","0:v:0","-map","1:a:0","-vf",vf,"-t",str(total),"-c:v","libx264",
            "-preset","veryfast","-crf","20","-threads","2","-pix_fmt","yuv420p",
            "-c:a","aac","-b:a","160k","-movflags","+faststart",dest,cwd=d)
    info=probe(dest); v=next(x for x in info["streams"] if x["codec_type"]=="video")
    a=next(x for x in info["streams"] if x["codec_type"]=="audio")
    assert (v["width"],v["height"],v["codec_name"],v["avg_frame_rate"],a["codec_name"])==(1080,1920,"h264","30/1","aac")
    seconds=float(info["format"]["duration"]); assert 15<=seconds<=25
    volumes=run("ffmpeg","-hide_banner","-nostats","-xerror","-threads","2","-i",dest,"-af","volumedetect","-f","null","-").decode()
    import re
    peak=float(re.search(r"max_volume: ([-\d.]+) dB",volumes)[1]); assert peak>-40
    return dict(file=dest.name,source=source,source_sha256=sha(src),sha256=sha(dest),duration=seconds,
                resolution="1080x1920",fps=30,codecs="H264/AAC",full_decode=True,peak_db=peak,
                language="en",tts="Flite synthetic US English",native_review="pending",
                commercial_rights_review="pending",publication=False,paid_api_spend=0,
                captions=base+".srt",dialogue=[{"speaker":r,"text":t} for r,_,t in lines])
def main():
    p=argparse.ArgumentParser(); p.add_argument("--sources",type=P,required=True);p.add_argument("--out",type=P,required=True)
    p.add_argument("--episodes",nargs="+",choices=["04","05","06"],default=["04","05","06"]); a=p.parse_args();a.out=a.out.resolve();a.sources=a.sources.resolve();a.out.mkdir(parents=True,exist_ok=True)
    old=(a.out/"PILOT_QA.json"); previous=json.loads(old.read_text()) if old.exists() else []
    result=[r for r in previous if not any(r["file"].endswith(n+".mp4") for n in a.episodes)]
    result += [render(a.sources,a.out,e) for e in EPISODES if e[0] in a.episodes]
    result.sort(key=lambda r:r["file"])
    (a.out/"PILOT_QA.json").write_text(json.dumps(result,ensure_ascii=False,indent=2))
    print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=="__main__":main()
