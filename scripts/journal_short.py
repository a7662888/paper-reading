"""Paper Reading only: validate a public brief and render its vertical teaching cards."""
import argparse, datetime as dt, hashlib, json, os, re, subprocess, tempfile, wave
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
    d = json.loads(path.read_text(encoding="utf-8"))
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

def google_tts():
    from google.auth import default
    from google.auth.transport.requests import AuthorizedSession
    project = os.environ.get('JOURNAL_TTS_PROJECT')
    if not project:
        raise ValueError('Configure the dedicated TTS project first')
    creds, _ = default(scopes=['https://www.googleapis.com/auth/cloud-platform'])
    session = AuthorizedSession(creds)
    def synthesize(text, path):
        import base64
        request = {'input': {'text': text},
                   'voice': {'languageCode': 'cmn-TW', 'name': 'cmn-TW-Standard-A'},
                   'audioConfig': {'audioEncoding': 'LINEAR16', 'speakingRate': 0.94,
                                   'sampleRateHertz': 24000}}
        try:
            response = session.post('https://texttospeech.googleapis.com/v1/text:synthesize',
                                    json=request, headers={'x-goog-user-project': project}, timeout=22)
        except Exception as exc:
            err = str(exc).lower()
            markers = {'attribute condition':'OIDC_ATTRIBUTE_CONDITION','service_disabled':'API_DISABLED',
                       'getaccesstoken':'IMPERSONATION','invalid_grant':'INVALID_GRANT',
                       'invalid_target':'INVALID_TARGET','permission_denied':'PERMISSION_DENIED',
                       'invalid audience':'INVALID_AUDIENCE'}
            detail=next((label for marker,label in markers.items() if marker in err),'UNCLASSIFIED')
            raise RuntimeError(f'TTS authentication or transport failed ({type(exc).__name__}/{detail}); no upload') from None
        if not response.ok:
            reason = 'UNKNOWN'
            try:
                details = response.json().get('error', {}).get('details', [])
                reasons = [d.get('reason', '') for d in details if isinstance(d, dict)]
                reason = next((r for r in reasons if re.fullmatch(r'[A-Z_]{1,70}', r)), reason)
            except (ValueError, TypeError, AttributeError):
                pass
            raise RuntimeError(f'TTS rejected: HTTP {response.status_code}, {reason}; no upload')
        try:
            path.write_bytes(base64.b64decode(response.json()['audioContent'], validate=True))
        except (ValueError, KeyError, TypeError, OSError):
            raise RuntimeError('TTS did not return usable audio; no upload') from None
    return synthesize

def cjk_font():
    if os.name == 'nt':
        return str(Path(os.environ['WINDIR']) / 'Fonts' / 'msjh.ttc'), 0
    match = subprocess.check_output(
        ['fc-match', '-f', '%{file}\n%{index}', 'Noto Sans CJK TC'], text=True
    )
    file, index = match.split('\n', 1)
    return file, int(index or '0')


def render(d, dest, *, synthesize=None):
    from PIL import Image, ImageDraw, ImageFont
    def run(*cmd):
        return subprocess.check_output(cmd, stderr=subprocess.PIPE, text=True)
    font_file, index = cjk_font()
    def font(n): return ImageFont.truetype(font_file, n, index=index)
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
        if synthesize is not None:
            total = 0
            for i, body in enumerate(d['cards']):
                wav = tmp/f'{i}.wav'
                synthesize(body, wav)
                with wave.open(str(wav)) as w:
                    duration = w.getnframes()/w.getframerate()
                if not 1.5 <= duration <= 21:
                    raise ValueError('Narration segment duration not in range')
                total += duration + 0.5
                run('ffmpeg','-nostdin','-v','error','-y','-loop','1','-framerate','24',
                    '-i',str(tmp/f'{i}.png'),'-i',str(wav),'-t',str(duration+0.5),
                    '-map','0:v:0','-map','1:a:0','-af','apad,aresample=48000',
                    '-c:v','libx264','-threads','2','-preset','veryfast','-crf','20',
                    '-pix_fmt','yuv420p','-c:a','aac','-ac','1','-ar','48000',str(tmp/f'{i}.mp4'))
            if not 22 <= total <= 86:
                raise ValueError('Narration duration not in range')
            manifest = tmp/'concat.txt'
            manifest.write_text(''.join(f"file '{i}.mp4'\n" for i in range(4)),encoding='utf-8')
            run('ffmpeg','-nostdin','-v','error','-y','-f','concat','-safe','1','-i',str(manifest),
                '-c:v','copy','-af','asetpts=N/SR/TB','-c:a','aac','-b:a','96k',
                '-movflags','+faststart',str(target))
            verify_media(target, narrated=True)
            return
        args=[]
        for i in range(4): args+=['-framerate','24','-loop','1','-t','8','-i',str(tmp/f'{i}.png')]
        run('ffmpeg','-nostdin','-v','error','-y','-filter_complex_threads','2',*args,
            '-filter_complex','[0:v][1:v][2:v][3:v]concat=n=4:v=1:a=0[v]',
            '-map','[v]','-an','-c:v','libx264','-threads','2','-preset','veryfast','-crf','20',
            '-pix_fmt','yuv420p','-movflags','+faststart',str(target))
        verify_media(target)

def verify_media(path, *, narrated=False):
    p=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(path)]))
    v=[s for s in p['streams'] if s['codec_type']=='video']
    if len(v)!=1 or (v[0]['width'],v[0]['height'],v[0]['codec_name'])!=(1080,1920,'h264'):
        raise ValueError('Unexpected video format or duration')
    a=[s for s in p['streams'] if s['codec_type']=='audio']
    duration=float(p['format']['duration'])
    if narrated:
        if len(a)!=1 or a[0]['codec_name']!='aac' or not 22 <= duration <= 87:
            raise ValueError('Narrated media requirement not met')
        pcm = subprocess.check_output(['ffmpeg','-nostdin','-v','error','-i',str(path),
            '-map','0:a:0','-ac','1','-ar','8000','-f','s16le','-'])
        from array import array
        samples=array('h'); samples.frombytes(pcm)
        audible=sum(abs(sample)>120 for sample in samples)
        if audible < len(samples)*0.08:
            raise ValueError('Narration appears silent')
    elif a or not 31.9 <= duration <= 32.1:
        raise ValueError('Preview format mismatch')
    subprocess.run(['ffmpeg','-nostdin','-v','error','-xerror','-i',str(path),'-f','null','-'],check=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('job',type=Path);p.add_argument('out',type=Path);a=p.parse_args();render(read_job(a.job),a.out)
