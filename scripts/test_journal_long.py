import copy,json, tempfile
from pathlib import Path
from types import SimpleNamespace
import journal_long as l
from journal_short import TZ,key
from datetime import datetime
D=json.load(open('journal-reading/mechanism-preview/khoo.json')); D.update(date=datetime.now(TZ).date().isoformat(),title='資料圖表：完整評讀 #Shorts')
with tempfile.TemporaryDirectory() as temp:
    root=Path(temp);p=root/(key(D['doi'])+'.json'); site=root/'index.html'; k=p.name
    receipt=root/'receipts'/k; short=root/'jobs'/k
    p.write_text(json.dumps(D)); base=f'<article data-doi="{D["doi"]}">'
    site.write_text(base+'</article>')
    calls=[]
    def save(path,d,msg):
        calls.append(d['status']); path.parent.mkdir(exist_ok=True); path.write_text(json.dumps(d))
    def insert(**kwargs):
        assert calls[-1]=='upload_reserved' and receipt.exists()
        assert '#Shorts' not in kwargs['body']['snippet']['title']
        assert kwargs['body']['status']['containsSyntheticMedia']
        assert D['doi'] in kwargs['body']['snippet']['description']
        calls.append('insert')
        return SimpleNamespace(execute=lambda **kw:{'id':'0123456789a'})
    def get(**kwargs):
        calls.append('list')
        return SimpleNamespace(execute=lambda:{'items':[{'status':{'privacyStatus':'public','uploadStatus':'processed'},'snippet':{'channelId':l.shorts.CHANNEL}}]})
    api=SimpleNamespace(videos=lambda:SimpleNamespace(insert=insert,list=get))
    def work(**kw):
        args=dict(root=root,site=site,save=save,refresh=lambda:None,media=lambda p:object(),render=lambda d,p:dict(decoded=True,narrated=True,duration=220))
        args.update(kw);return l.process(api,p,root/'out',**args)
    short.parent.mkdir();short.write_text('{}'); assert work()=='short queue collision';short.unlink()
    site.write_text(base+'<a href="https://youtu.be/abc">existing</a></article>'); assert 'already-linked' in work();site.write_text(base+'</article>')
    try:work(render=lambda *_:dict(decoded=True,narrated=False,duration=221))
    except ValueError:pass
    else:raise AssertionError('silent media passed')
    assert not calls
    assert work()=='verified';assert calls==['upload_reserved','insert','processing','list','verified']
    assert 'already reserved' in work();assert calls.count('insert')==1
    receipt.unlink();calls.clear()
    good=api.videos
    def badinsert(**kwargs):raise TimeoutError()
    api.videos=lambda:SimpleNamespace(insert=badinsert)
    try:work()
    except RuntimeError:pass
    else:raise AssertionError('ambiguous upload not trapped')
    api.videos=good;assert 'already reserved' in work();assert calls==['upload_reserved'];receipt.unlink()
    calls.clear()
    def racing():short.write_text('{}')
    assert work(refresh=racing).startswith('queue changed'); assert not calls;short.unlink()
    def push_failed(*a):raise IOError('side effects rejected')
    try:work(save=push_failed)
    except IOError:pass
    else:raise AssertionError('failed reservation not trapped')
    assert not calls
print('8 mock scenarios passed: queue/site collision, silent reject, verified upload, repeat blocked, timeout, race, failed reservation.')
