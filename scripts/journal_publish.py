"""Publish only audited Journal Reading renders to the pinned personal channel."""
import datetime as dt
import json
import os
import subprocess
import time
from pathlib import Path

from journal_short import TZ, key, read_job, render, verify_media, google_tts

ROOT = Path('journal-reading')
CHANNEL = 'UC523zMhkWsy3Cjuv0Huae5g'

def git(*args):
    subprocess.run(['git',*args],check=True)

def save(path, obj, name):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    git('add','--',str(path)); git('commit','-m',name)
    # The digest may reach main while rendering; never force-push or clobber it.
    git('pull','--rebase','origin','main'); git('push','origin','HEAD:main')

def client():
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    from googleapiclient.discovery import build
    env=('JOURNAL_YOUTUBE_CLIENT_ID','JOURNAL_YOUTUBE_CLIENT_SECRET','JOURNAL_YOUTUBE_REFRESH_TOKEN')
    if any(not os.environ.get(k) for k in env):
        raise SystemExit('Configure dedicated Journal Reading YouTube OAuth; no upload attempted.')
    credentials=Credentials(None,client_id=os.environ[env[0]],client_secret=os.environ[env[1]],
        refresh_token=os.environ[env[2]],token_uri='https://oauth2.googleapis.com/token',
        scopes=['https://www.googleapis.com/auth/youtube.upload','https://www.googleapis.com/auth/youtube.readonly'])
    credentials.refresh(Request())
    api=build('youtube','v3',credentials=credentials,cache_discovery=False)
    channels=api.channels().list(part='id',mine=True).execute().get('items',[])
    if len(channels)!=1 or channels[0].get('id')!=CHANNEL:
        raise SystemExit('Authorized account is not the pinned YouTube channel; no upload attempted.')
    return api

def current_jobs():
    today=dt.datetime.now(TZ).date()
    for p in sorted((ROOT/'jobs').glob('*.json')):
        j=read_job(p)
        age=(today-dt.date.fromisoformat(j['date'])).days
        if 0 <= age < 7:
            yield p,j

def process(api,path,d,out):
    from googleapiclient.http import MediaFileUpload
    import re
    k=key(d['doi']); receipt=ROOT/'receipts'/f'{k}.json'
    status=json.loads(receipt.read_text()) if receipt.exists() else {}
    if status.get('doi',d['doi']) != d['doi']:
        raise SystemExit('Receipt DOI mismatch')
    if status.get('status')=='verified': return
    if status and not status.get('video_id'):
        print(f'{k}: prior upload intent is unresolved; manual reconciliation; not retrying.');return
    if not status:
        render(d,out,synthesize=google_tts())
        verify_media(out,narrated=True)
        # Durable, non-retriable reservation: ambiguous network outcomes cannot double-upload.
        status={'doi':d['doi'],'status':'upload_reserved','visibility':'public','narrated':True}
        save(receipt,status,'Reserve Journal Reading upload '+k)
        meta={'snippet':{'title':d['title']+' #Shorts','description':d['citation']+'\n原文：https://doi.org/'+d['doi']+'\n文獻導讀，非個人醫療建議。旁白為合成語音。',
            'categoryId':'28','defaultLanguage':'zh-Hant'},'status':{'privacyStatus':'public','selfDeclaredMadeForKids':False,'containsSyntheticMedia':True}}
        try:
            v=api.videos().insert(part='snippet,status',body=meta,media_body=MediaFileUpload(str(out),mimetype='video/mp4',resumable=True)).execute(num_retries=0)
        except Exception:
            raise SystemExit('Upload result uncertain or rejected; durable reservation retained; do not retry automatically.') from None
        if not re.fullmatch(r'[A-Za-z0-9_-]{11}',v.get('id','')):
            raise SystemExit('No valid returned video ID; reconcile without retrying.')
        status.update(status='processing',video_id=v['id'])
        save(receipt,status,'Record accepted Journal Reading upload '+k)
    for n in range(12):
        data=api.videos().list(part='status,snippet',id=status['video_id']).execute().get('items',[])
        v=data[0] if data else {}
        s=v.get('status',{})
        if s.get('uploadStatus') in {'failed','rejected','deleted'}:
            raise SystemExit('YouTube did not process the video; keep link off the website.')
        if s.get('uploadStatus')=='processed':
            if s.get('privacyStatus')!='public' or status.get('visibility')!='public' or status.get('narrated') is not True or v.get('snippet',{}).get('channelId')!=CHANNEL:
                raise SystemExit('Video is not available with the intended channel/visibility; do not link it.')
            status.update(status='verified',url='https://youtu.be/'+status['video_id'],channel_id=CHANNEL)
            save(receipt,status,'Verify Journal Reading YouTube link '+k);return
        if n<11:time.sleep(10)
    print(f'{k}: YouTube processing pending; no public link yet.')

if __name__=='__main__':
    import sys
    mode=sys.argv[1]
    if mode not in {'render','publish','preflight'}:raise SystemExit('Invalid mode')
    if mode=='preflight':
        import tempfile
        import wave
        client()
        with tempfile.TemporaryDirectory() as tmp:
            wav=Path(tmp)/'voice.wav'
            google_tts()('這是文獻導讀的語音驗證，不會上傳影片。',wav)
            with wave.open(str(wav)) as audio:
                if audio.getnframes()/audio.getframerate()<1:
                    raise SystemExit('TTS returned insufficient audio')
        print('Pinned channel and Taiwan Mandarin synthesis verified. No uploads attempted.')
        raise SystemExit(0)
    jobs=list(current_jobs())
    if not jobs: raise SystemExit(0)
    if mode=='publish' and os.environ.get('JOURNAL_YOUTUBE_AUTOPUBLISH')!='true':
        raise SystemExit('Autopublish disabled; no upload attempted.')
    api=client() if mode=='publish' else None
    for path,d in jobs:
        out=Path(os.environ['RUNNER_TEMP'])/'journal-shorts'/(path.stem+'.mp4')
        rec=ROOT/'receipts'/path.name
        if mode=='render':
            if not rec.exists():render(d,out)
        else: process(api,path,d,out)
