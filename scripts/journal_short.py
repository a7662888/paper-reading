"""Paper Reading only: validate a public brief and render its vertical teaching cards."""
import argparse, datetime as dt, hashlib, json, os, re, shutil, subprocess, tempfile
from pathlib import Path

DOI = re.compile(r'10\.\d{4,9}/[-._;()/:a-z0-9]+', re.I)
BAD = re.compile(r'https?://|[\w.+-]+@[\w.-]+\.[a-z]{2,}|[<>\x00-\x1f]|病歷號|病患姓名|身分證字號|TEAMS\.MICROSOFT', re.I)
TZ = dt.timezone(dt.timedelta(hours=8))
HEADINGS = ('研究問題', '怎麼研究', '主要發現', '怎麼解讀')

def key(doi):
    return hashlib.sha256(doi.lower().encode()).hexdigest()[:20]

def safe(value, lo, hi):
    if not isinstance(value, str) or value != value.strip() or not lo <= len(value) <= hi or BAD.search(value):
        raise ValueError('Unsafe, missing, or overlong public teaching text')
    return value

def read_job(path):
    d = json.loads(path.read_text())
    if set(d) != {'doi','date','title','citation','cards','editorial_check'}:
        raise ValueError('Unexpected job fields')
    doi = d['doi']
    if not isinstance(doi, str) or not DOI.fullmatch(doi) or doi != doi.lower() or path.stem != key(doi):
        raise ValueError('DOI/key mismatch')
    dt.date.fromisoformat(d['date'])
    safe(d['title'], 5, 48); safe(d['citation'], 4, 48)
    if d['editorial_check'] != 'source-reviewed' or not isinstance(d['cards'], list) or len(d['cards']) != 4:
        raise ValueError('Source review or required sections missing')
    for c in d['cards']:
        safe(c, 8, 70)
    return d

def wrap(text, draw, font, width):
    # Keep ASCII clinical abbreviations/words together; wrap CJK by character.
    tokens = re.findall(r'[a-zA-Z0-9./+%−-]+|.', text)
    rows = ['']
    for token in tokens:
        if draw.textlength(rows[-1] + token, font=font) <= width:
            rows[-1] += token
        else:
            rows.append(token.lstrip())
        if draw.textlength(rows[-1], font=font) > width:
            raise ValueError('Unbreakable text')
    return '\n'.join(rows)

def render(d, dest):
    from PIL import Image, ImageDraw, ImageFont
    def run(*cmd):
        return subprocess.check_output(cmd, stderr=subprocess.PIPE, text=True)
    font_file = run('fc-match','-f','%{file}','Noto Sans CJK TC').strip()
    idx = run('fc-match','-f','%{index}','Noto Sans CJK TC').strip()
    def font(n): return ImageFont.truetype(font_file, n, index=int(idx or '0'))
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        for i, body in enumerate(d['cards']):
            im = Image.new('RGB',(1080,1920),'#071726'); dr=ImageDraw.Draw(im)
            dr.rounded_rectangle((82,295,934,1538),radius=42,outline='#32647b',width=3,fill='#102838')
            dr.text((120,335),'JOURNAL READING',font=font(29),fill='#82efde')
            dr.text((120,420),wrap(d['title'],dr,font(53),750),font=font(53),fill='#f0f7fa',spacing=14)
            dr.text((120,685),f'{i+1:02d} / 04   {HEADINGS[i]}',font=font(36),fill='#82efde')
            block=wrap(body,dr,font(63),745)
            if dr.multiline_textbbox((120,780),block,font=font(63),spacing=25)[3] > 1340:
                raise ValueError('Card overflows subtitle safe zone')
            dr.multiline_text((120,780),block,font=font(63),spacing=25,fill='#ffffff')
            dr.text((120,1380),wrap(d['citation'],dr,font(29),730),font=font(29),fill='#c0d3de')
            for n in range(4):
                dr.rounded_rectangle((120+n*166,1486,270+n*166,1496),5,fill='#82efde' if n<=i else '#284655')
            im.save(tmp/f'{i}.png')
        target=dest.resolve(); target.parent.mkdir(parents=True,exist_ok=True)
        args=[]
        for i in range(4): args+=['-framerate','24','-loop','1','-t','8','-i',str(tmp/f'{i}.png')]
        run('ffmpeg','-nostdin','-v','error','-y','-filter_complex_threads','2',*args,
            '-filter_complex','[0:v][1:v][2:v][3:v]concat=n=4:v=1:a=0[v]',
            '-map','[v]','-an','-c:v','libx264','-threads','2','-preset','veryfast','-crf','20',
            '-pix_fmt','yuv420p','-movflags','+faststart',str(target))
        verify_media(target)

def verify_media(path):
    p=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(path)]))
    v=[s for s in p['streams'] if s['codec_type']=='video']
    if len(v)!=1 or (v[0]['width'],v[0]['height'],v[0]['codec_name'])!=(1080,1920,'h264') or not 31.9 <= float(p['format']['duration']) <=32.1:
        raise ValueError('Unexpected video format or duration')
    subprocess.run(['ffmpeg','-nostdin','-v','error','-xerror','-i',str(path),'-f','null','-'],check=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('job',type=Path);p.add_argument('out',type=Path);a=p.parse_args();render(read_job(a.job),a.out)
