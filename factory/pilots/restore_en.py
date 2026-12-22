"""Re-edit three previously generated silent pilot concepts with offline US English Flite.
Requires FFmpeg (libflite/libass/libx264), ffprobe and DejaVu Sans. No API/publish.
Visuals come from the three owner-supplied original Gemini clips, not new generation.
New fictional dialogue, not a transcription; intended for private review.
"""
import argparse, json, pathlib, subprocess, tempfile, wave, hashlib, textwrap
P=pathlib.Path
EPISODES=[
 ("01","THE NEW CEO","gemini_generated_video (4).mp4",
   [("Mr. Welcome","rms","I came to Moscow for two hours."),
    ("Mr. Welcome","rms","My cat has already taken over the penthouse."),
    ("Mr. Welcome","rms","So, who is the boss now?"),
    ("Mr. Billionaire","kal16","You. On a two week trial.")],True),
 ("02","THE RETURN TICKET","gemini_generated_video.mp4",
   [("Mr. Welcome","rms","We are staying for just one night."),
    ("Mr. Happy","awb","I canceled our flight home."),
    ("Mr. Welcome","rms","Who gave you permission?"),
    ("Mr. Happy","awb","The sofa. It looked lonely.")],False),
 ("03","THE BILLIONAIRE VIEW","gemini_generated_video (3).mp4",
   [("Mr. Welcome","rms","I booked one night in Moscow."),
    ("Mr. Welcome","rms","Ten minutes later, I felt like a billionaire."),
    ("Miss Welcome AI","slt","Your personal assistant has arrived."),
    ("Mr. Billionaire","kal16","I charge by the nap.")],True),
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
    no,title,source,lines,mask=episode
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
            timeline.append((start,end,role,line)); pause(.5 if i<3 else .85)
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
        ass+=event(0,total,"Series",160,"MR. BILLIONAIRE VS. THE WORLD")
        ass+=event(0,total,"Title",260,title)
        ass+=event(0,total,"Footer",1575,"IA Welcome to Moscow")
        ass+=event(0,total,"Footer",1640,"Fictional comedy • preview")
        for a,b,role,line in timeline:
            ass+=event(a,b,"Speaker",1085 if mask else 1195,role.upper())
            ass+=event(a,b,"Captions",1156 if mask else 1266,r"\N".join(textwrap.wrap(line,width=30)))
        ass+=event(timeline[-1][1]+.3,total,"Captions",1156 if mask else 1266,"FOLLOW THE SHOW")
        (d/"captions.ass").write_text(ass)
        # Remove pre-burned Russian marketing copy from first/third sources.
        # Keep the shot proportional; no stretch. Source has a 10 s video track.
        crop=("trim=duration=4.9,crop=1280:570:0:150," if no=="03" else
              "trim=duration=5.5,crop=1280:530:0:170," if mask else "")
        speed=2.2 if no=="03" else 2.0 if mask else total/10
        vf=(crop+"setpts="+str(speed)+"*PTS,fps=30,"+("tpad=stop_mode=clone:stop_duration=5," if mask else "")+"scale=1080:-2,"
            "pad=1080:1920:0:500:color=0x121b2b,setsar=1,ass=captions.ass")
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
    p.add_argument("--episodes",nargs="+",choices=["01","02","03"],default=["01","02","03"]); a=p.parse_args();a.out=a.out.resolve();a.sources=a.sources.resolve();a.out.mkdir(parents=True,exist_ok=True)
    old=(a.out/"PILOT_QA.json"); previous=json.loads(old.read_text()) if old.exists() else []
    result=[r for r in previous if not any(r["file"].endswith(n+".mp4") for n in a.episodes)]
    result += [render(a.sources,a.out,e) for e in EPISODES if e[0] in a.episodes]
    result.sort(key=lambda r:r["file"])
    (a.out/"PILOT_QA.json").write_text(json.dumps(result,ensure_ascii=False,indent=2))
    print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=="__main__":main()
