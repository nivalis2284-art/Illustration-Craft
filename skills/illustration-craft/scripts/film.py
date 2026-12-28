"""Local, silent drawing demos. Python + ffmpeg/ffprobe. Window diagnostics use PyAV/NumPy."""
from fractions import Fraction as F
import argparse
import json
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory


def meta(path):
    if not Path(path).is_file():
        raise ValueError("Provide a local file")
    return json.loads(sp.check_output(["ffprobe","-v","error","-of","json",
        "-show_streams","-show_chapters","-show_format",str(Path(path).resolve())]))


def video(info):
    tracks=[s for s in info["streams"] if s["codec_type"]=="video"]
    if len(tracks)!=1:
        raise ValueError("Choose a single video stream first")
    return tracks[0]


def audit(path, decode=True):
    info=meta(path)
    v=video(info)
    fps=F(v["avg_frame_rate"])
    tb=F(v["time_base"])
    pts=sp.check_output(["ffprobe","-v","error","-select_streams","v:0",
        "-of","csv=p=0","-show_entries","packet=pts",str(Path(path).resolve())],text=True)
    stamps=sorted(int(l.split(",")[0]) for l in pts.splitlines() if l.strip(", "))
    if not stamps or fps<=0:
        raise ValueError("Missing timestamp or invalid frame rate")
    max_error=max(abs((s-stamps[0])-i/float(fps*tb)) for i,s in enumerate(stamps))
    dup=len(stamps)-len(set(stamps))
    result=dict(width=v["width"],height=v["height"],fps=str(fps),packets=len(stamps),
                timeline_seconds=float(len(stamps)/fps),start=float(stamps[0]*tb),
                duplicate_pts=dup,max_error_ticks=round(max_error,6),
                chapters=len(info["chapters"]),size=Path(path).stat().st_size,
                codec=v['codec_name'],colour=v.get('color_space','unknown'))
    if decode:
        raw=sp.check_output(["ffmpeg","-v","error","-xerror","-nostdin","-i",
            str(Path(path).resolve()),"-map","0:v:0","-an","-fps_mode","passthrough",
            "-progress","pipe:1","-f","null","-"],text=True)
        result["decoded"]=int([l.split("=")[1] for l in raw.splitlines() if l.startswith("frame=")][-1])
        if result["decoded"]!=len(stamps):
            raise ValueError("Check packets versus decoded frames")
    if dup or max_error>1.00001:
        raise ValueError(f"Variable frame rate or discontinuity. Check the timeline. {result}")
    return result


def escape(s):
    return ''.join(('\\'+c if c in '\\#=;' else c) for c in s.replace('\n',' ').replace('\r',' '))


def speed(path, output, factor, crf):
    """Retain the CFR, aspect and chapters. Downsample by frame index on a rational grid."""
    src,dst=Path(path).resolve(),Path(output).resolve()
    info=meta(src)
    v=video(info)
    if factor<1 or not 0<=crf<=51 or dst.suffix.lower()!='.mp4':
        raise ValueError("Need a factor >=1, CRF 0..51 and new MP4")
    if dst.exists():
        raise FileExistsError(dst)
    if any(s['codec_type'] in ['audio','subtitle'] for s in info['streams']):
        raise ValueError("For silent demos only. Explicitly decide how to handle audio/subtitles")
    if v['width']%2 or v['height']%2 or any(t.get("rotation",0) for t in v.get('side_data_list',[])):
        raise ValueError("Resolve rotation and 4:2:0 dimensions explicitly")
    pre=audit(src,False)
    fps=F(pre['fps'])
    if abs(pre['start'])>1e-6:
        raise ValueError("Normalize timeline to zero first")
    frames=round(pre['packets']/factor)
    if frames<1:
        raise ValueError("Output shorter than one frame")
    data=[';FFMETADATA1']
    expected=[]
    for ch in info['chapters']:
        rate=F(ch['time_base'])
        a,b=[min(frames,max(0,round(int(ch[k])*rate*fps/factor))) for k in ('start','end')]
        if a>=b:
            raise ValueError("Chapter too short after retiming. Merge or omit deliberately")
        label=ch.get('tags',{}).get('title','')
        data.extend(['[CHAPTER]',f'TIMEBASE={1/fps}',f'START={a}',f'END={b}','title='+escape(label)])
        expected.append((a,b,label))
    with TemporaryDirectory() as tmp:
        txt=Path(tmp)/'markers.ffmeta'
        txt.write_text('\n'.join(data)+'\n',encoding='utf-8')
        # Anchor both ends. A one-frame result retains only the finished picture.
        last=pre['packets']-1
        index=f"floor(selected_n*{last}/{frames-1}+0.5)" if frames>1 else str(last)
        expr=f"select='eq(n,{index})',settb=expr={1/fps},setpts=N"
        cmd=['ffmpeg','-hide_banner','-v','error','-xerror','-n','-nostdin','-i',str(src),
             '-f','ffmetadata','-i',str(txt),'-map','0:v:0','-map_metadata','1','-map_chapters','1',
             '-an','-vf',expr,'-frames:v',str(frames),'-r',str(fps),'-fps_mode','cfr',
             '-c:v','libx264','-preset','slow','-crf',str(crf),'-pix_fmt','yuv420p',
             '-video_track_timescale',str(fps.numerator*100),'-movflags','+faststart',str(dst)]
        sp.run(cmd,check=True)
    result=audit(dst)
    if (result['decoded']!=frames or F(result['fps'])!=fps or result['chapters']!=len(expected)
            or any(result[k]!=pre[k] for k in ('width','height'))):
        raise ValueError(f"Output mismatch. Inspect {result}")
    for c,(a,b,label) in zip(meta(dst)['chapters'],expected):
        if (c.get('tags',{}).get('title','')!=label or
            max(abs(int(c[k])*F(c['time_base'])*fps-n) for k,n in [('start',a),('end',b)])>F(1,2)):
            raise ValueError("Check retimed chapter metadata")
    return result


def window(path,start,stop,roi,threshold):
    """PTS seconds. Inspect one specific brush stroke from just before to just after."""
    import av
    import numpy as np
    from art_check import progress
    if not 0<=start<stop or threshold<0:
        raise ValueError("Need ordered, nonnegative times and tolerance")
    targets=np.linspace(start,stop,5)
    images=[]
    times=[]
    peak=0
    path=str(Path(path).resolve())
    x,y,w,h=roi
    with av.open(path) as reader:
        stream=reader.streams.video[0]
        if min(x,y)<0 or min(w,h)<=0 or x+w>stream.width or y+h>stream.height:
            raise ValueError("Window outside coded video")
        reader.seek(int(start/stream.time_base),stream=stream)
        prev=None
        seen=0
        for f in reader.decode(stream):
            t=float(f.pts*stream.time_base)
            if t+1e-8<start:
                continue
            rgb=f.to_ndarray(format='rgb24',src_colorspace=1) if f.colorspace==1 else f.to_ndarray(format='rgb24')
            crop=rgb[y:y+h,x:x+w].copy()
            if prev is not None:
                peak=max(peak,int((np.abs(crop.astype('i2')-prev).max(axis=2)>threshold).sum()))
            prev=crop
            seen+=1
            while len(images)<5 and t+1e-8>=targets[len(images)]:
                images.append(crop)
                times.append(t)
            if len(images)==5:
                break
    if len(set(times))<5:
        raise ValueError("Pick five distinct samples within duration. Inspect short dots directly")
    return dict(times=times,decoded=seen,max_pixels_changing_in_one_frame=peak,
                samples=[progress(images[0],m,images[-1],threshold) for m in images[1:4]])


def main():
    p=argparse.ArgumentParser(description=__doc__)
    modes=p.add_subparsers(dest="mode",required=True)
    a=modes.add_parser("audit")
    a.add_argument("path")
    a.add_argument("--packets-only",action="store_true")
    s=modes.add_parser("speed")
    s.add_argument("path")
    s.add_argument("output")
    s.add_argument("--factor",type=F,required=True)
    s.add_argument("--crf",type=int,required=True)
    w=modes.add_parser("motion")
    w.add_argument("path")
    w.add_argument("--start",type=float,required=True)
    w.add_argument("--end",type=float,required=True)
    w.add_argument("--xywh",type=int,nargs=4,required=True)
    w.add_argument("--tol",type=int,required=True)
    opt=p.parse_args()
    if opt.mode=="audit":
        data=audit(opt.path,not opt.packets_only)
    elif opt.mode=="speed":
        data=speed(opt.path,opt.output,opt.factor,opt.crf)
    else:
        data=window(opt.path,opt.start,opt.end,opt.xywh,opt.tol)
    print(json.dumps(data,ensure_ascii=False,indent=2))


if __name__=="__main__":
    main()
