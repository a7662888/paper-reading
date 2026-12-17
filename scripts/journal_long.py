"""Journal Reading long-form dispatch; never used by the review-only workflow."""
import json, os, re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

import journal_mechanism as animation
import journal_publish as shorts
from journal_short import key, google_tts

class SiteCard(HTMLParser):
    def __init__(self,doi):
        super().__init__(); self.doi=doi; self.in_card=False; self.matches=0; self.has_video=False

    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=='article':
            self.in_card=a.get('data-doi','').lower()==self.doi
            self.matches+=int(self.in_card)
        elif self.in_card and tag in {'a','iframe'}:
            url=a.get('href') or a.get('src') or ''
            host=urlsplit(url).hostname
            if host in {'www.youtube.com','youtube.com','youtu.be','m.youtube.com','www.youtube-nocookie.com','youtube-nocookie.com'}:
                self.has_video=True

    def handle_endtag(self,tag):
        if tag=='article': self.in_card=False

def inspect_queue(path,root=shorts.ROOT,site=Path('index.html')):
    d=json.loads(path.read_text())
    # Reject stale/future/unreviewed inputs before any platform operation.
    animation.checked(d)
    k=key(d['doi'])
    if path.stem!=k: raise ValueError('long job filename does not match DOI')
    receipt=root/'receipts'/f'{k}.json'
    if (root/'jobs'/f'{k}.json').exists(): return None,'short queue collision'
    if receipt.exists():
        r=json.loads(receipt.read_text())
        if r.get('doi')!=d['doi']: raise ValueError('receipt DOI mismatch')
        if r.get('kind')!='long' or r.get('status')!='processing':
            return None,'already reserved or recorded'
        if not re.fullmatch(r'[A-Za-z0-9_-]{11}',r.get('video_id','')):
            raise ValueError('invalid saved video ID')
        if r.get('visibility')!='public' or r.get('narrated') is not True:
            raise ValueError('invalid saved long receipt')
        return (d,receipt,r),'verify existing upload only'
    card=SiteCard(d['doi']);card.feed(site.read_text())
    if card.matches!=1 or card.has_video:return None,'missing, duplicate or already-linked site card'
    return (d,receipt,{}),'eligible'

def metadata(d):
    # A long video is never tagged as a Short.
    title=re.sub(r'(?i)#shorts\b','',d['title']).strip()
    if not title: raise ValueError('missing long title')
    return {'snippet':{'title':title,'description':d['citation']+'\n原文：https://doi.org/'+d['doi']
        +'\n解讀限制：'+d['limitation']+'\n圖表為解說重繪；旁白為合成語音。文獻導讀，非個人醫療建議。',
        'categoryId':'28','defaultLanguage':'zh-Hant'},
        'status':{'privacyStatus':'public','selfDeclaredMadeForKids':False,'containsSyntheticMedia':True}}

def process(api,path,out,*,root=shorts.ROOT,site=Path('index.html'),
            save=shorts.save, refresh=lambda:shorts.git('pull','--ff-only','origin','main'),
            render=None, media=None):
    item,reason=inspect_queue(path,root,site)
    if not item: return reason
    d,receipt,state=item
    if not state:
        meta=metadata(d)
        if render is None:
            render=lambda d,out:animation.render(d,out,google_tts())
        qa=render(d,out)
        if not qa.get('decoded') or qa.get('narrated') is not True or not 180<=qa.get('duration',0)<=480:
            raise ValueError('long media QA failed')
        refresh()
        again,reason=inspect_queue(path,root,site)
        if again is None or again[0]!=d or again[2]:return 'queue changed during render: '+reason
        state={'doi':d['doi'],'kind':'long','status':'upload_reserved','visibility':'public','narrated':True}
        # Push without rebasing the reservation. If remote advanced after our preceding
        # check, git rejects; do not upload, even if unrelated changes caused rejection.
        save(receipt,state,'Reserve Journal Reading long '+path.stem)
        if media is None:
            from googleapiclient.http import MediaFileUpload
            media=lambda p:MediaFileUpload(str(p),mimetype='video/mp4',resumable=True)
        try:
            response=api.videos().insert(part='snippet,status',body=meta,media_body=media(out)).execute(num_retries=0)
        except Exception:
            raise RuntimeError('Upload result uncertain; reservation kept; do not repeat') from None
        vid=response.get('id','')
        if not re.fullmatch(r'[A-Za-z0-9_-]{11}',vid):raise RuntimeError('Missing or invalid video ID; reconcile reservation')
        state.update(status='processing',video_id=vid)
        save(receipt,state,'Record accepted Journal Reading long '+path.stem)
    response=api.videos().list(part='snippet,status',id=state['video_id']).execute().get('items',[])
    if len(response)!=1: return 'YouTube processing verification pending'
    v=response[0];status=v.get('status',{})
    if status.get('uploadStatus') in {'failed','rejected','deleted'}:
        raise RuntimeError('YouTube failed to process long video; do not link or retry')
    if status.get('uploadStatus')!='processed':return 'YouTube processing verification pending'
    if status.get('privacyStatus')!='public' or v.get('snippet',{}).get('channelId')!=shorts.CHANNEL:
        raise ValueError('wrong channel or visibility: no link')
    state.update(status='verified',url='https://youtu.be/'+state['video_id'],channel_id=shorts.CHANNEL)
    save(receipt,state,'Verify Journal Reading long '+path.stem)
    return 'verified'

def save_no_rebase(path,obj,message):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n')
    shorts.git('add','--',str(path));shorts.git('commit','-m',message)
    shorts.git('push','origin','HEAD:main')

if __name__=='__main__':
    if os.getenv('JOURNAL_YOUTUBE_AUTOPUBLISH')!='true' or os.getenv('JOURNAL_LONG_ENABLED')!='true':
        raise SystemExit('Both Journal Reading enable switches are required.')
    api=None
    for p in sorted((shorts.ROOT/'long-jobs').glob('*.json')):
        try:
            item,reason=inspect_queue(p)
        except ValueError as exc:
            print(f'{p.stem}: rejected: {exc}');continue
        if item is None:
            print(f'{p.stem}: {reason}');continue
        if api is None: api=shorts.client()
        out=Path(os.environ['RUNNER_TEMP'])/'journal-long'/(p.stem+'.mp4')
        print(f'{p.stem}: '+process(api,p,out,save=save_no_rebase))
