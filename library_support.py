"""Persistent local repository library. Standard library only."""
import base64, json, os, re, secrets, time, urllib.parse
from pathlib import Path

def atomic(path, data):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8');os.replace(tmp,path)

class Library:
    def __init__(self, root, source, studio):
        self.root=Path(root);self.root.mkdir(parents=True,exist_ok=True);self.m=studio;self.index=self.root/'library.json'
        if self.index.exists():self.d=json.loads(self.index.read_text(encoding='utf-8'))
        else:
            self.d={'version':1,'active':None,'entries':{}}
            key=secrets.token_hex(8);work=self.root/'projects'/key
            old=self.root/'draft.json'
            if old.exists():
                work.mkdir(parents=True,exist_ok=True)
                atomic(work/'draft.json',json.loads(old.read_text(encoding='utf-8')))
                marker=self.root/'created_repository.json'
                if marker.exists():atomic(work/marker.name,json.loads(marker.read_text(encoding='utf-8')))
            draft=studio.Draft(work,source)
            # A completed 1.0 marker has no verified branch SHA: never guess it.
            self.d['entries'][key]={'id':key,'label':draft.d['settings']['name'],'created':time.time(),'archived':False}
            self.d['active']=key;self.save()
        self.active=self.open(self.d['active'])
    def save(self):atomic(self.index,self.d)
    def entry(self,key):
        if not isinstance(key,str) or not re.fullmatch('[a-f0-9]{16}',key) or key not in self.d['entries']:raise ValueError('Проект библиотеки не найден')
        return self.d['entries'][key]
    def work(self,key):self.entry(key);return self.root/'projects'/key
    def open(self,key):
        e=self.entry(key)
        if e.get('archived'):raise ValueError('Сначала восстановите проект из архива')
        draft=self.m.Draft(self.work(key),None);self.d['active']=key;self.save();self.active=draft;return draft
    def add(self,settings,files=None,remote=None):
        self.m.valid_settings(settings);key=secrets.token_hex(8);work=self.root/'projects'/key
        draft=self.m.Draft(work,None);draft.d['settings']=dict(settings)
        if files is None:draft.blank()
        else:draft.d['files']=dict(files)
        draft.base=dict(draft.d['files']) if remote else {}
        if remote:draft.d['remote']=remote
        draft.save()
        self.d['entries'][key]={'id':key,'label':settings['name'],'created':time.time(),'archived':False}
        self.d['active']=key;self.save();self.active=draft;return draft
    def snapshot(self,key):
        work=self.work(key);draft=self.m.Draft(work,None)
        p=work/'history'/(str(time.time_ns())+'.json');atomic(p,draft.d)
        for old in sorted(p.parent.glob('*.json'))[:-20]:old.unlink()
    def view(self):
        result=[]
        for key,e in self.d['entries'].items():
            draft=self.m.Draft(self.work(key),None);remote=draft.d.get('remote')
            changed=sum(1 for n,b in draft.d['files'].items() if draft.base.get(n)!=b)+len(set(draft.base)-set(draft.d['files']))
            result.append({**e,'settings':draft.d['settings'],'remote':remote,'files':len(draft.d['files']),'changed':changed,'saved':draft.data.stat().st_mtime,'backups':len(list((draft.work/'history').glob('*.json')))})
        return {'active':self.d['active'],'entries':result,'root':str(self.root)}
    def rename(self,key,label):
        if not isinstance(label,str) or not label.strip() or len(label)>150:raise ValueError('Название карточки: от 1 до 150 символов')
        self.entry(key)['label']=label.strip();self.save()
    def archive(self,key,value):
        if key==self.d['active'] and value:raise ValueError('Нельзя архивировать открытый проект. Сначала откройте другой.')
        self.entry(key)['archived']=bool(value);self.save()
    def restore(self,key):
        if key!=self.d['active']:raise ValueError('Сначала откройте проект')
        work=self.work(key);versions=sorted((work/'history').glob('*.json'))
        if not versions:raise ValueError('Резервных снимков пока нет')
        d=json.loads(versions[-1].read_text(encoding='utf-8'));draft=self.m.Draft(work,None)
        # Keep current remote head: restoring files must not roll back tracking.
        if draft.d.get('remote'):
            d['remote']=draft.d['remote'];d['baseline']=dict(draft.base)
        if (work/'before_restore.json').exists():(work/'before_restore.json').unlink()
        atomic(work/'before_restore.json',draft.d)
        draft.d=d;draft.base=dict(d.get('baseline',{}));draft.save();self.active=draft;return draft

def download(studio,owner,name,branch,token):
    if not re.fullmatch(r'[A-Za-z0-9-]{1,39}',owner) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,100}',name) or name in ('.','..'):raise ValueError('Укажите owner и имя репозитория GitHub')
    repo='/repos/'+owner+'/'+name;meta=studio.github('GET',repo,token)
    if meta.get('archived'):raise ValueError('Удалённый репозиторий архивирован')
    branch=branch or meta['default_branch']
    settings={'owner':owner,'name':name,'description':meta.get('description') or '', 'private':bool(meta['private']),'branch':branch};studio.valid_settings(settings)
    head=studio.github('GET',repo+'/git/ref/heads/'+urllib.parse.quote(branch,safe=''),token)['object']['sha']
    commit=studio.github('GET',repo+'/git/commits/'+head,token)
    tree=studio.github('GET',repo+'/git/trees/'+commit['tree']['sha']+'?recursive=1',token)
    if tree.get('truncated'):raise ValueError('GitHub вернул неполное дерево; импорт остановлен')
    files={};managed=[];skipped=[];total=0
    for node in tree['tree']:
        if node['type']=='tree':continue
        path=studio.path_ok(node['path'])
        if node['type']!='blob' or node.get('mode') not in ('100644','100755'):raise ValueError('Не поддерживается submodule/symlink: '+path)
        if not studio.allowed(path):skipped.append(path);continue
        if len(files)>=1200 or node.get('size',0)>studio.MAX_FILE:raise ValueError('Превышен лимит файлов импорта')
        blob=studio.github('GET',repo+'/git/blobs/'+node['sha'],token)
        if blob.get('encoding')!='base64':raise ValueError('Неизвестная кодировка GitHub blob')
        raw=base64.b64decode(blob['content']);total+=len(raw)
        if len(raw)>studio.MAX_FILE or total>studio.MAX_TOTAL:raise ValueError('Превышен размер импорта')
        files[path]=base64.b64encode(raw).decode();managed.append(path)
    remote={'id':meta['id'],'owner':owner,'name':name,'branch':branch,'sha':head,'url':meta['html_url'],'paths':managed,'skipped':skipped,'modes':{n['path']:n['mode'] for n in tree['tree'] if n['path'] in files}}
    return settings,files,remote
