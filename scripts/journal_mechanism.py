"""Narrated original Journal Reading flow animation. No upload functionality.
Production input is solely source-reviewed published scholarship. Preview uses
an explicitly supplied local voice function, not the production CLI.
"""
import datetime as dt
import argparse, json, math, re, subprocess, tempfile, wave
from pathlib import Path
from journal_short import cjk_font, TZ, DOI, key, safe, wrap, google_tts
W,H,FPS=1920,1080,12
PALETTE=('#9beee0','#7cc9ff','#ffcf8a','#e0b9ff')
BG='#061927'


def chart_rows(chart):
    if set(chart) != {'kind','axis','rows'}: raise ValueError('chart shape')
    kind=chart['kind'];safe(chart['axis'],3,35)
    rows=chart['rows']
    if kind not in {'proportion','ratio'} or not isinstance(rows,list) or not 1<=len(rows)<=4:
        raise ValueError('chart type or size')
    points=[]
    for r in rows:
        safe(r['label'],2,20)
        if kind=='proportion':
            if set(r)!={'label','n','N'} or type(r['n']) is not int or type(r['N']) is not int or not 0<=r['n']<=r['N'] or not r['N']:
                raise ValueError('invalid numerator or denominator')
            n,N=r['n'],r['N']; p=n/N; z=1.95996398454; z2=z*z
            m=(p+z2/(2*N))/(1+z2/N)
            d=z*math.sqrt(p*(1-p)/N+z2/(4*N*N))/(1+z2/N)
            points.append((r['label'],p,max(0,m-d),min(1,m+d),f'{n}/{N}  |  {p:.1%}  [{max(0,m-d):.1%}, {min(1,m+d):.1%}]'))
        else:
            if set(r)!={'label','estimate','low','high'}: raise ValueError('effect row shape')
            e,l,h=(r[k] for k in ('estimate','low','high'))
            if any(type(a) not in {int,float} or not math.isfinite(a) for a in (e,l,h)) or not .01<=l<=e<=h<=100:
                raise ValueError('invalid reported effect or 95% CI')
            points.append((r['label'],e,l,h,f'{e}  [{l}, {h}]'))
    return points

def draw_chart(dr,chart,active,phase,fonts):
    rows=chart_rows(chart);prop=chart['kind']=='proportion'
    x0,x1=625,1740
    if prop:
        ticks=[0,.25,.5,.75,1]; x=lambda v:x0+(x1-x0)*v
    else:
        lo=min(-1,math.floor(math.log2(min(r[2] for r in rows))));hi=max(1,math.ceil(math.log2(max(r[3] for r in rows))))
        ticks=[2**j for j in range(lo,hi+1)];x=lambda v:x0+(x1-x0)*(math.log2(v)-lo)/(hi-lo)
    for value in ticks:
        xx=x(value)
        dr.line((xx,400,xx,676),fill='#6a95aa' if value==1 and not prop else '#29495b',width=2)
        dr.text((xx,686),f'{value:.0%}' if prop else f'{value:g}',font=fonts[24],fill='#c9e2ec',anchor='mt')
    dr.text((x0,730),chart['axis']+('  |  95% Wilson CI（依原始計數重算）' if prop else '  |  對數刻度；原文 95% CI'),font=fonts[24],fill='#c9e2ec')
    for i,(label,p,l,h,detail) in enumerate(rows):
        y=427+i*64; color=PALETTE[i] if i<=active else '#7f9eab'
        dr.text((126,y),label,font=fonts[28],fill=color,anchor='lm')
        dr.text((126,y+29),detail,font=fonts[24],fill='#e2eef4',anchor='lm')
        if prop: dr.rounded_rectangle((x0,y-7,max(x0+1,x(p)),y+7),radius=5,fill=color)
        dr.line((x(l),y,x(h),y),width=4,fill='#f6fbff')
        for v in (l,h):dr.line((x(v),y-7,x(v),y+7),width=3,fill='#f6fbff')
        xp=x(p);dr.ellipse((xp-7,y-7,xp+7,y+7),fill=color,outline='#ffffff',width=2)
        if i==active:
            rad=11+int(4*(1+math.sin(phase*math.tau)))
            dr.ellipse((xp-rad,y-rad,xp+rad,y+rad),outline=color,width=2)

def checked(job, *, preview=False, review=False, pilot=False):
    fields={'doi','title','citation','editorial_check','scenes','limitation'}
    if not preview and not review and not pilot:
        fields.add('date')
        date=job.get('date')
        if not isinstance(date,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',date) or not 0<=(dt.datetime.now(TZ).date()-dt.date.fromisoformat(date)).days<7:
            raise ValueError('missing, future or stale editorial date')
    if not set(job).issuperset(fields) or not set(job).issubset(fields | {'date'}): raise ValueError('unexpected fields')
    if not isinstance(job['doi'],str) or not DOI.fullmatch(job['doi']) or job['doi']!=job['doi'].lower(): raise ValueError('invalid DOI')
    if job['editorial_check']!='source-reviewed': raise ValueError('no source-review gate')
    safe(job['title'],5,48); safe(job['citation'],4,100);safe(job['limitation'],8,100)
    max_scenes = 4 if pilot else 12
    if not isinstance(job['scenes'],list) or not (1 if (preview or pilot) else 3)<=len(job['scenes'])<=max_scenes: raise ValueError('scene count')
    for s in job['scenes']:
        kind = 'chart' if 'chart' in s else 'steps'
        if set(s)!= {'title','source_locator',kind,'cues'}: raise ValueError('scene shape')
        safe(s['title'],4,42);safe(s['source_locator'],4,55)
        if kind=='chart':
            count=len(chart_rows(s['chart']))
        else:
            count=len(s['steps'])
            if not isinstance(s['steps'],list) or not 2<=len(s['steps'])<=4: raise ValueError('step count')
        for step in s.get('steps',[]):
            if set(step)!= {'label','detail','symbol'}: raise ValueError('step shape')
            safe(step['label'],2,16);safe(step['detail'],3,32)
            if step['symbol'] not in {'cell','barrier','antibody','signal','receptor','tissue'}: raise ValueError('unsupported icon')
        min_cues = 1 if pilot else 2
        if not isinstance(s['cues'],list) or not min_cues<=len(s['cues'])<=40: raise ValueError('cue count')
        seq=[]
        for c in s['cues']:
            if set(c)!= {'text','step'} or type(c['step']) is not int or not 0<=c['step']<count: raise ValueError('cue shape')
            safe(c['text'],2,65);seq.append(c['step'])
        if seq!=sorted(seq) or (not pilot and set(seq)!=set(range(count))): raise ValueError('each step must be covered in order')
    return job


def _first_per_step(cues, limit):
    picked, seen = [], set()
    for c in cues:
        if c['step'] not in seen:
            picked.append(dict(c))
            seen.add(c['step'])
            if len(picked) >= limit:
                break
    return picked


def select_pilot_job(job, *, review=True):
    """Extract a 60-90s representative pilot (opening + main chart + limitation)."""
    checked(job, review=review)
    scenes = job['scenes']
    selected = []
    used = set()

    # 1. Opening scene
    s0 = dict(scenes[0])
    s0['cues'] = _first_per_step(s0['cues'], 3)
    selected.append(s0)
    used.add(0)

    # 2. Main result chart (or second scene if no chart)
    chart_idx = next((idx for idx, sc in enumerate(scenes) if idx not in used and 'chart' in sc), None)
    if chart_idx is None and len(scenes) > 1:
        chart_idx = 1
    if chart_idx is not None:
        sc = dict(scenes[chart_idx])
        sc['cues'] = _first_per_step(sc['cues'], 4)
        selected.append(sc)
        used.add(chart_idx)

    # 3. Limitation scene/cues
    lim_kws = ('限制', '回溯', '因果', '偏差', '不能')
    rem = [(idx, sc) for idx, sc in enumerate(scenes) if idx not in used]
    if rem:
        lim_idx, lim_sc = None, None
        for idx, sc in rem:
            if any(k in sc['title'] or k in sc['source_locator'] for k in lim_kws) or any(
                any(k in c['text'] for k in lim_kws) for c in sc['cues']
            ):
                lim_idx, lim_sc = idx, sc
                break
        if lim_sc is None:
            lim_idx, lim_sc = rem[-1]
        sc_copy = dict(lim_sc)
        matching = [dict(c) for c in sc_copy['cues'] if any(k in c['text'] for k in lim_kws)]
        sc_copy['cues'] = matching[:2] if matching else [dict(c) for c in sc_copy['cues'][-2:]]
        selected.append(sc_copy)

    pilot_job = dict(job)
    pilot_job['scenes'] = selected
    return checked(pilot_job, review=True, pilot=True)

def ff(*args):
    subprocess.run(['ffmpeg','-nostdin','-v','error','-y',*map(str,args)],check=True)
def ffprobe(path):
    return json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(path)]))
def duration_wav(path):
    with wave.open(str(path)) as w: return w.getnframes()/w.getframerate()

def render(job, dest, synth, *, preview=False, review=False, pilot=False):
    from PIL import Image, ImageDraw, ImageFont

    checked(job,preview=preview,review=review,pilot=pilot)
    dest=Path(dest).resolve();dest.parent.mkdir(parents=True,exist_ok=True)
    fontfile, font_index = cjk_font()
    font={n:ImageFont.truetype(fontfile,n,index=font_index) for n in (24,28,32,36,42,48,54,64,72)}
    def paint_text(dr,xy,text,n,fill,width,limit_y=None):
        body=wrap(text,dr,font[n],width)
        if limit_y and dr.multiline_textbbox(xy,body,font=font[n],spacing=9)[3]>limit_y: raise ValueError('Text overflows')
        dr.multiline_text(xy,body,font=font[n],fill=fill,spacing=9)
    def symbol(dr,kind,x,y,color,alive,phase):
        # Conceptual symbols, not biological anatomical scale.
        def circle(cx,cy,r,fill,outline=None,width=3):
            dr.ellipse((cx-r,cy-r,cx+r,cy+r),fill=fill,outline=outline,width=width)
        if kind in {'cell','tissue'}:
            circle(x,y,75,'#133d4c',color,6);circle(x,y,33,'#26556b',color,3)
            for i in range(7):
                a=i*math.tau/7;circle(x+int(54*math.cos(a)),y+int(54*math.sin(a)),6,color)
        elif kind=='antibody':
            for dx in (-42,42):
                dr.line((x,y+54,x,y-8,x+dx,y-65),fill=color,width=17,joint='curve')
            circle(x,y-6,13,'#102939',color)
        elif kind=='barrier':
            for dx in (-63,-21,21,63):
                dr.rounded_rectangle((x+dx-15,y-66,x+dx+15,y+66),radius=12,fill='#264a5a',outline=color,width=3)
        elif kind=='receptor':
            dr.line((x-72,y+40,x+72,y+40),fill='#51718a',width=10)
            dr.line((x,y+50,x,y-35,x-38,y-65),fill=color,width=16)
            dr.line((x,y-35,x+38,y-65),fill=color,width=16)
        else:
            pts=[(x-80,y+40),(x-28,y-50),(x+25,y+30),(x+75,y-45)]
            dr.line(pts,fill=color,width=12,joint='curve')
            for px,py in pts:circle(px,py,13,color)
        if alive:
            r=88+int(7*math.sin(phase*math.tau))
            dr.ellipse((x-r,y-r,x+r,y+r),outline=color,width=3)
    def frame(scene,i,cue,phase,progress):
        im=Image.new('RGB',(W,H),BG);dr=ImageDraw.Draw(im)
        dr.rounded_rectangle((70,55,1850,999),radius=32,fill='#0c2534',outline='#224b5d',width=3)
        dr.text((120,78),'JOURNAL READING  /  ORIGINAL CONCEPT ANIMATION',font=font[28],fill='#76d9d4')
        paint_text(dr,(120,128),job['title'],64,'#f6fbff',1660,230)
        paint_text(dr,(120,240),f'{i+1:02d}  |  '+scene['title'],48,'#b0dbee',1640,330)
        dr.line((120,334,1800,334),fill='#325466',width=2)
        if 'chart' in scene:
            draw_chart(dr,scene['chart'],cue['step'],phase,font)
        else:
            count=len(scene['steps']);gap=28;total=1680;bw=(total-(count-1)*gap)//count;left=120;cy=506
            active=cue['step']
            for n,step in enumerate(scene['steps']):
                x=left+n*(bw+gap); cx=x+bw//2; col=PALETTE[n] if n<=active else '#517080'
                dr.rounded_rectangle((x,365,x+bw,738),radius=28,fill='#174454' if n==active else '#102d3b',outline=col,width=5 if n==active else 2)
                dr.text((x+20,382),f'{n+1:02d}',font=font[32],fill=col)
                symbol(dr,step['symbol'],cx,cy+int(8*math.sin(phase*math.tau/2)) if n==active else cy,col,n==active,phase)
                paint_text(dr,(x+22,591),step['label'],42,'#ffffff' if n<=active else '#8ea5af',bw-44,660)
                paint_text(dr,(x+22,660),step['detail'],28,'#c9e2ec' if n<=active else '#7895a1',bw-44,731)
                if n<count-1:
                    px=x+bw+gap//2;dr.polygon([(px-8,cy-12),(px+9,cy),(px-8,cy+12)],fill=PALETTE[n] if n<active else '#416071')
        dr.rounded_rectangle((120,774,1800,881),radius=20,fill='#04141e')
        for size in (48,42,36,32):
            cap=wrap(cue['text'],dr,font[size],1610)
            if dr.multiline_textbbox((150,780),cap,font=font[size],spacing=7)[3]<=878:
                dr.multiline_text((150,780),cap,font=font[size],fill='#ffffff',spacing=7);break
        else: raise ValueError('Caption overflows')
        paint_text(dr,(120,905),job['citation']+'  |  DOI: '+job['doi'],24,'#b5cbd5',1640,946)
        paint_text(dr,(120,944),scene['source_locator']+'  ·  '+job['limitation'],24,'#a6c4d3',1640,990)
        dr.rounded_rectangle((120,1018,1800,1030),radius=5,fill='#274c60')
        dr.rounded_rectangle((120,1018,120+max(2,int(1680*progress)),1030),radius=5,fill='#75e0d9')
        return im
    with tempfile.TemporaryDirectory() as td:
        td=Path(td);segments=[];timestamps=[];total=0
        flat=[(i,s,c) for i,s in enumerate(job['scenes']) for c in s['cues']]
        # Build all audio before rendering. Fail closed if any speech clip is missing.
        for n,(i,s,c) in enumerate(flat):
            wav=td/f'{n}.wav';synth(c['text'],wav)
            seconds=duration_wav(wav)
            if not 0.4<=seconds<=32: raise ValueError('invalid voice segment duration')
            aud=subprocess.check_output(['ffmpeg','-nostdin','-v','error','-i',str(wav),'-ac','1','-ar','8000','-f','s16le','-'])
            from array import array
            pcm=array('h',aud)
            if not pcm or sum(abs(x)>120 for x in pcm)<len(pcm)*0.06: raise ValueError('silent narration segment')
            frames=math.ceil((seconds+(0 if preview else .18))*FPS);secs=frames/FPS
            timestamps.append((i,s,c,wav,frames,secs));total+=secs
        if not ((25<=total<=75) if preview else (45<=total<=105) if pilot else (180<=total<=480)): raise ValueError('runtime outside educational target')
        elapsed=0
        for n,(i,s,c,wav,frames,secs) in enumerate(timestamps):
            raw=td/f'{n}.mp4';proc=subprocess.Popen(['ffmpeg','-nostdin','-v','error','-y','-f','rawvideo','-pixel_format','rgb24','-video_size',f'{W}x{H}','-framerate',str(FPS),'-i','-','-i',str(wav),'-map','0:v:0','-map','1:a:0','-af','volume=-2dB,apad,aresample=48000','-t',str(secs),'-r','24','-c:v','libx264','-threads','2','-preset','veryfast','-crf','21','-pix_fmt','yuv420p','-c:a','aac','-ac','1','-ar','48000',str(raw)],stdin=subprocess.PIPE)
            try:
                for k in range(frames):
                    im=frame(s,i,c,k/FPS,(elapsed+k/FPS)/total)
                    proc.stdin.write(im.tobytes())
            finally:
                proc.stdin.close()
            if proc.wait():raise RuntimeError('encode failed')
            segments.append(raw);elapsed+=secs
        manifest=td/'concat.txt';manifest.write_text(''.join(f"file '{p.name}'\n" for p in segments))
        ff('-f','concat','-safe','1','-i',manifest,'-c','copy','-movflags','+faststart',dest)
    media=ffprobe(dest);video=[s for s in media['streams'] if s['codec_type']=='video'];audio=[s for s in media['streams'] if s['codec_type']=='audio']
    if len(video)!=1 or (video[0]['width'],video[0]['height'],video[0]['codec_name'])!=(W,H,'h264') or len(audio)!=1 or (audio[0]['codec_name'],audio[0]['sample_rate'],audio[0]['channels'])!=('aac','48000',1): raise ValueError('format QA failed')
    duration=float(media['format']['duration'])
    if abs(float(video[0]['duration'])-float(audio[0]['duration']))>.4 or abs(duration-total)>.5: raise ValueError('AV duration QA failed')
    subprocess.run(['ffmpeg','-nostdin','-v','error','-xerror','-i',str(dest),'-f','null','-'],check=True)
    vol=subprocess.run(['ffmpeg','-nostdin','-hide_banner','-i',str(dest),'-vn','-af','volumedetect','-f','null','-'],check=True,capture_output=True,text=True).stderr
    levels={label:float(value) for label,value in re.findall(r'(mean_volume|max_volume): (-?[0-9.]+) dB',vol)}
    if not -36<=levels.get('mean_volume',-100)<=-8 or not -25<=levels.get('max_volume',0)<=-1:
        raise ValueError('final narration level or peak headroom QA failed')
    return {'mean_dbfs':levels['mean_volume'],'peak_dbfs':levels['max_volume'],'duration':round(duration,3),'video':'1920x1080/H.264','audio':'AAC/48kHz mono','scenes':len(job['scenes']),'cues':len(flat),'decoded':True,'narrated':True,'preview':preview,'pilot':pilot}

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('job',type=Path);p.add_argument('out',type=Path);mode=p.add_mutually_exclusive_group();mode.add_argument('--preview',action='store_true');mode.add_argument('--full-review',action='store_true');mode.add_argument('--pilot',action='store_true');a=p.parse_args()
    d=json.loads(a.job.read_text(encoding='utf-8'))
    if a.pilot:
        d=select_pilot_job(d,review=True)
        print(json.dumps(render(d,a.out,google_tts(),preview=False,review=True,pilot=True),ensure_ascii=False))
    else:
        checked(d,preview=a.preview,review=a.full_review)
        if not (a.preview or a.full_review) and a.job.stem!=key(d['doi']): raise SystemExit('DOI filename mismatch')
        print(json.dumps(render(d,a.out,google_tts(),preview=a.preview,review=a.full_review),ensure_ascii=False))
