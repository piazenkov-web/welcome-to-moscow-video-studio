"""Episode 07, original fictional dialogue over owner-provided footage.
Offline shot/reverse-shot comedy preview; not a transcript or lip-sync.
"""
import argparse
import json
from pathlib import Path
import tempfile
import textwrap
import wave
from continue_en import run, stamp
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from factory import check_qa, sha

SOURCE="gemini_generated_video.mp4"
NAME="IA_Welcome_Billionaire_EN_07"
# role, voice, original dialogue, start, end, frame crop (w,h,x,y)
SHOTS=[
 ("Mr. Welcome","rms","Mr. Happy, why should I hire you?",2.4,4.6,"576:720:60:0"),
 ("Mr. Happy","awb","I never miss a meeting. Especially lunch.",5.1,7.1,"480:600:680:120"),
 ("Mr. Billionaire","kal16","Interesting. What salary do you want?",5.8,7.8,"432:540:848:180"),
 ("Mr. Happy","awb","Two biscuits a day.",7.1,9.3,"480:600:600:120"),
 ("Mr. Billionaire","kal16","You're hired. I'll take the biscuits.",7.7,9.8,"432:540:810:180"),
]

def main():
 p=argparse.ArgumentParser(description=__doc__)
 p.add_argument("--sources",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
 a=p.parse_args();src=(a.sources/SOURCE).resolve();out=a.out.resolve();out.mkdir(parents=True,exist_ok=True)
 rate=48000; audio=bytearray(); timeline=[]; clips=[]
 with tempfile.TemporaryDirectory() as tmp:
  d=Path(tmp)
  for i,(role,voice,line,start,end,crop) in enumerate(SHOTS):
   (d/"line.txt").write_text(line)
   run("ffmpeg","-v","error","-y","-f","lavfi","-i",f"flite=textfile=line.txt:v={voice}",
       "-af","loudnorm=I=-18:LRA=7:TP=-2","-ar",rate,"-ac",2,"-c:a","pcm_s16le",d/"line.wav",cwd=d)
   with wave.open(str(d/"line.wav"),"rb") as w: pcm=w.readframes(w.getnframes())
   lead=.1; tail=.55 if i<len(SHOTS)-1 else 1.3
   begin=len(audio)/192000; speech=len(pcm)/192000
   frames=round((lead+speech+tail)*30+.4999)
   seconds=frames/30
   audio.extend(bytes(round(lead*rate)*4)); audio.extend(pcm)
   audio.extend(bytes(frames*6400-round(lead*rate)*4-len(pcm)))
   timeline.append((begin+lead,begin+lead+speech,role,line))
   clip=d/f"shot{i}.mp4"
   # Preserve original aspect; tighter shot on each speaker.
   vf=f"trim=start={start}:end={end},setpts=(PTS-STARTPTS)*{seconds/(end-start)},crop={crop},fps=30,scale=1080:1350,pad=1080:1920:0:220:color=0x101c24,setsar=1,tpad=stop_mode=clone:stop_duration=1"
   run("ffmpeg","-v","error","-y","-threads",2,"-i",src,"-an","-vf",vf,"-frames:v",frames,
       "-c:v","libx264","-preset","veryfast","-crf",20,"-pix_fmt","yuv420p","-threads",2,clip)
   clips.append(clip)
  total=len(audio)/192000
  assert 15<=total<=25,total
  (d/"list.txt").write_text("".join(f"file '{x.name}'\n" for x in clips))
  with wave.open(str(d/"narration.wav"),"wb") as w:
   w.setparams((2,2,rate,0,"NONE","not compressed"));w.writeframes(audio)
  srt="\n\n".join(f"{i}\n{stamp(s)} --> {stamp(e)}\n{role}: {line}" for i,(s,e,role,line) in enumerate(timeline,1))
  (out/(NAME+".srt")).write_text(srt+"\n")
  ass="""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Series,DejaVu Sans,34,&H00D6EAF0,&H00FFFFFF,&H00141C10,&H00000000,-1,0,0,0,100,100,1,0,1,1,0,8,50,50,0,1
Style: Title,DejaVu Sans,56,&H00FFFFFF,&H00FFFFFF,&H00141C10,&H00000000,-1,0,0,0,100,100,0,0,1,1,0,8,50,50,0,1
Style: Speaker,DejaVu Sans,38,&H006AD9FD,&H00FFFFFF,&H00000000,&H90000000,-1,0,0,0,100,100,0,0,1,4,0,8,60,60,0,1
Style: Line,DejaVu Sans,56,&H00FFFFFF,&H00FFFFFF,&H00000000,&H90000000,-1,0,0,0,100,100,0,0,3,12,0,8,60,60,0,1
Style: Footer,DejaVu Sans,32,&H00D6EAF0,&H00FFFFFF,&H00141C10,&H00000000,-1,0,0,0,100,100,0,0,1,1,0,8,50,50,0,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
  def event(s,e,style,y,line):
   return f"Dialogue: 0,{stamp(s,True)},{stamp(e,True)},{style},,0,0,0,,{{\\pos(540,{y})}}{line}\n"
  ass+=event(0,total,"Series",55,"MR. BILLIONAIRE VS. THE WORLD")
  ass+=event(0,total,"Title",112,"THE CEO INTERVIEW")
  ass+=event(0,total,"Footer",1650,"IA Welcome to Moscow")
  ass+=event(0,total,"Footer",1710,"Fictional comedy • preview")
  for s,e,role,line in timeline:
   ass+=event(s,e,"Speaker",1280,role.upper())
   ass+=event(s,e,"Line",1350,r"\N".join(textwrap.wrap(line,27)))
  ass+=event(timeline[-1][1]+.15,total,"Line",1350,"FOLLOW THE SHOW")
  (d/"captions.ass").write_text(ass)
  dest=out/(NAME+".mp4")
  run("ffmpeg","-v","error","-y","-f","concat","-safe","0","-i",d/"list.txt","-i",d/"narration.wav",
      "-vf","ass=captions.ass","-map","0:v","-map","1:a","-c:v","libx264","-crf",20,"-preset","veryfast",
      "-threads",2,"-pix_fmt","yuv420p","-c:a","aac","-b:a","160k","-movflags","+faststart","-t",total,dest,cwd=d)
 qa=check_qa(dest)
 qa.update(source=SOURCE,source_sha256=sha(src),language="en",tts="Flite synthetic US English",
           publication=False,paid_api_spend=0,native_review="pending",commercial_rights_review="pending")
 (out/"PILOT_07_QA.json").write_text(json.dumps(qa,indent=2))
 print(json.dumps(qa))
if __name__=="__main__":main()
