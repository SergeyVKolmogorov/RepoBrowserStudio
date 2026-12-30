#!/usr/bin/env python3
"""Repo Browser Studio: local repository drafts, preview and explicit GitHub creation."""
import sys
from library_support import Library, atomic, download
from path_support import Paths

PATHS=None

LIBRARY=None

import argparse, base64, difflib, hashlib, html, io, json, mimetypes, os, re
import secrets, threading, time, urllib.error, urllib.parse, urllib.request, webbrowser, zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path, PurePosixPath

MAX_FILE=8*1024*1024
MAX_TOTAL=40*1024*1024
SKIP={'.git','.venv','venv','node_modules','__pycache__','.pytest_cache','logs','.idea','.vscode'}
BLOCK={'.env','id_rsa','id_ed25519','credentials.json'}
LOCK=threading.RLock()
JOB={'state':'idle','progress':'','url':None}

def path_ok(name):
    if not isinstance(name,str) or name in ('','.','..') or '\\' in name or any(ord(c)<32 for c in name):
        raise ValueError('Недопустимое имя файла')
    p=PurePosixPath(name)
    if p.is_absolute() or '..' in p.parts or str(p)!=name or '.git' in p.parts:
        raise ValueError('Путь должен быть относительным, без .. и .git')
    return name

def allowed(name):
    p=PurePosixPath(name)
    return not any(x in SKIP for x in p.parts) and p.name not in BLOCK and not p.name.startswith('.env.') and p.suffix.lower() not in {'.pyc','.pem','.key','.p12','.pfx','.jsonl'}

def text_of(raw):
    if b'\0' in raw:return None
    try:return raw.decode('utf-8')
    except UnicodeDecodeError:return None

def inline(s):
    s=html.escape(s)
    s=re.sub(r'`([^`]+)`',r'<code>\1</code>',s)
    s=re.sub(r'\*\*([^*]+)\*\*',r'<strong>\1</strong>',s)
    s=re.sub(r'(?<!\*)\*([^*]+)\*(?!\*)',r'<em>\1</em>',s)
    def link(m):
        label,url=m.groups()
        if url.startswith(('https://','http://','mailto:','#')):
            return '<a rel="noreferrer noopener" target="_blank" href="'+html.escape(html.unescape(url),quote=True)+'">'+label+'</a>'
        return '<span class="local-link" title="Локальная ссылка: откройте файл в дереве">'+label+'</span>'
    return re.sub(r'(?<!!)\[([^\]]+)\]\(([^\s)]+)\)',link,s)

def markdown(s):
    out=[];lines=s.splitlines();i=0;lst=False
    while i<len(lines):
        line=lines[i]
        if line.startswith('```'):
            if lst:out.append('</ul>');lst=False
            lang=line[3:].strip();block=[];i+=1
            while i<len(lines) and not lines[i].startswith('```'):block.append(lines[i]);i+=1
            out.append('<pre><code>'+html.escape('\n'.join(block))+'</code></pre>');i+=1;continue
        if i+1<len(lines) and '|' in line and re.fullmatch(r'[\s|:\-]+',lines[i+1]) and '-' in lines[i+1]:
            heads=line.strip().strip('|').split('|');out.append('<table><thead><tr>'+''.join('<th>'+inline(x.strip())+'</th>' for x in heads)+'</tr></thead><tbody>');i+=2
            while i<len(lines) and '|' in lines[i] and lines[i].strip():
                out.append('<tr>'+''.join('<td>'+inline(x.strip())+'</td>' for x in lines[i].strip().strip('|').split('|'))+'</tr>');i+=1
            out.append('</tbody></table>');continue
        m=re.match(r'^(#{1,6})\s+(.*)',line)
        li=re.match(r'^\s*(?:[-*]|\d+\.)\s+(.*)',line)
        if not li and lst:out.append('</ul>');lst=False
        if m:
            n=len(m[1]);out.append(f'<h{n}>'+inline(m[2])+f'</h{n}>')
        elif li:
            if not lst:out.append('<ul>');lst=True
            item=li[1];item=re.sub(r'^\[ \] ', '☐ ',item);item=re.sub(r'^\[[xX]\] ', '☑ ',item)
            out.append('<li>'+inline(item)+'</li>')
        elif line.startswith('>'):out.append('<blockquote>'+inline(line[1:].strip())+'</blockquote>')
        elif line.strip() in ('---','***'):out.append('<hr>')
        elif line.strip():out.append('<p>'+inline(line)+'</p>')
        i+=1
    if lst:out.append('</ul>')
    return ''.join(out)

class Draft:
    def __init__(self,work,source):
        self.work=work;self.work.mkdir(parents=True,exist_ok=True)
        self.data=work/'draft.json'
        if self.data.exists():
            self.d=json.loads(self.data.read_text(encoding='utf-8'));self.base=dict(self.d.get('baseline',self.d['files']))
        else:
            self.d={'settings':{'name':'new-project','owner':'','description':'Описание нового проекта','private':True,'branch':'main'},'files':{}}
            self.base={}
            if source and source.is_dir():
                for p in sorted(source.rglob('*')):
                    if p.is_symlink() or not p.is_file():continue
                    n=p.relative_to(source).as_posix()
                    if allowed(n):self.d['files'][path_ok(n)]=base64.b64encode(p.read_bytes()).decode()
                self.base=dict(self.d['files'])
            else:self.blank()
            self.save()
        self.validate()
    def blank(self):
        name=self.d['settings'].get('name','new-project')
        templates={'README.md':f'# {name}\n\nОписание проекта.\n\n## Запуск\n\nДобавьте инструкции.\n',
          '.gitignore':'__pycache__/\n.venv/\n.env\n.env.*\nlogs/\n',
          'CONTRIBUTING.md':'# Участие в разработке\n\nОпишите правила участия, запуск тестов и порядок pull request.\n',
          'SECURITY.md':'# Безопасность\n\nНе публикуйте секреты. Укажите приватный канал сообщения об уязвимостях.\n',
          'CHANGELOG.md':'# История изменений\n\n## Первый релиз\n\nНачальная версия.\n',
          'LICENSE_NOTE.md':'# Лицензирование\n\nЛицензия не выбрана. Укажите правообладателя и утверждённые условия до публичного распространения.\n',
          '.github/ISSUE_TEMPLATE/bug_report.md':'---\nname: Ошибка\nabout: Воспроизводимая проблема\n---\n\n## Окружение\n\n## Шаги\n\n## Ожидание и результат\n',
          '.github/pull_request_template.md':'## Изменения\n\n## Проверка\n\n- [ ] Тесты\n- [ ] Документация\n- [ ] Нет секретов\n'}
        self.d['files']={n:base64.b64encode(t.encode()).decode() for n,t in templates.items()};self.base={}
    def validate(self):
        if len(self.d['files'])>1200:raise ValueError('Лимит 1200 файлов')
        total=0
        for n in self.d['files']:
            if any(str(parent) in self.d['files'] for parent in PurePosixPath(n).parents if str(parent)!='.'):
                raise ValueError('Конфликт файла и папки: '+n)
        for n,b in self.d['files'].items():
            path_ok(n);raw=base64.b64decode(b,validate=True);total+=len(raw)
            if len(raw)>MAX_FILE:raise ValueError('Один файл не более 8 МиБ: '+n)
        if total>MAX_TOTAL:raise ValueError('Суммарно не более 40 МиБ')
    def save(self):
        self.validate();self.d['baseline']=self.base
        tmp=self.data.with_suffix('.tmp');tmp.write_text(json.dumps(self.d,ensure_ascii=False),encoding='utf-8');os.replace(tmp,self.data)
    def digest(self):
        return hashlib.sha256(json.dumps({'settings':self.d['settings'],'files':self.d['files']},sort_keys=True).encode()).hexdigest()
    def warnings(self):
        result=[]
        for n,b in self.d['files'].items():
            t=text_of(base64.b64decode(b)) or ''
            if not allowed(n) or re.search(r'(?:gh[pousr]_[A-Za-z0-9]{25,}|github_pat_[A-Za-z0-9_]{30,}|-----BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY-----|AKIA[A-Z0-9]{16})',t):
                result.append(n)
        return result
    def view(self):
        return {'settings':self.d['settings'],'files':[{'path':n,'size':len(base64.b64decode(b)),'text':text_of(base64.b64decode(b)) is not None,'status':'added' if n not in self.base else 'modified' if b!=self.base[n] else 'unchanged'} for n,b in sorted(self.d['files'].items())], 'digest':self.digest(),'warnings':self.warnings(),'job':dict(JOB),'remote':self.d.get('remote')}

def github(method,path,token,data=None):
    raw=None if data is None else json.dumps(data).encode()
    req=urllib.request.Request('https://api.github.com'+path,data=raw,method=method,headers={'Authorization':'Bearer '+token,'Accept':'application/vnd.github+json','X-GitHub-Api-Version':'2022-11-28','User-Agent':'RepoBrowserStudio/1.2','Content-Type':'application/json'})
    try:
        with urllib.request.urlopen(req,timeout=60) as res:return json.load(res)
    except urllib.error.HTTPError as e:
        try:msg=json.loads(e.read()).get('message','GitHub API error')
        except Exception:msg='GitHub API error'
        raise RuntimeError(f'GitHub HTTP {e.code}: {msg}') from None
    except urllib.error.URLError:raise RuntimeError('Не удалось связаться с api.github.com. Проверьте интернет и TLS.') from None

def valid_settings(s):
    if not re.fullmatch(r'[A-Za-z0-9_.-]{1,100}',s.get('name','')) or s['name'] in ('.','..'):raise ValueError('Имя: 1–100 латинских букв, цифр, точек, _ и -')
    if s.get('owner') and not re.fullmatch(r'[A-Za-z0-9-]{1,39}',s['owner']):raise ValueError('Некорректный владелец GitHub')
    branch=s.get('branch','main')
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._/-]{0,100}',branch) or any(x in branch for x in ['..','//','@{']) or branch.endswith(('.','/','.lock')) or any(x.startswith('.') for x in branch.split('/')):raise ValueError('Некорректная ветка')
    if len(s.get('description',''))>350:raise ValueError('Описание: максимум 350 символов')
    if type(s.get('private')) is not bool:raise ValueError('Укажите видимость')

def publish(snapshot,token):
    s=snapshot['settings'];owner=s['owner'];name=s['name'];repo='/repos/'+owner+'/'+name
    target=DRAFT;marker=target.work/'created_repository.json';created=None
    if snapshot.get('remote'):return update_existing(snapshot,token,target)
    def progress(t):
        with LOCK:JOB['progress']=t
    try:
        progress('Проверка учётной записи')
        user=github('GET','/user',token)
        if marker.exists():
            saved=json.loads(marker.read_text(encoding='utf-8'))
            if saved.get('full_name','').lower()==(owner+'/'+name).lower() and not saved.get('complete'):created=saved
        if created:
            live=github('GET',repo,token)
            if live['id']!=created['id']:raise RuntimeError('Репозиторий восстановления имеет другой ID')
            if created.get('base_sha') is None:raise RuntimeError('Начальный SHA не был сохранён. Проверьте созданный репозиторий вручную; автоматический повтор заблокирован.')
            current=github('GET',repo+'/git/ref/heads/'+urllib.parse.quote(created['default_branch'],safe=''),token)
            if current['object']['sha']!=created['base_sha']:raise RuntimeError('В удалённом репозитории появились изменения. Автоматическое продолжение остановлено.')
            progress('Продолжение ранее прерванной первой публикации')
        else:
            progress('Создание нового репозитория')
            endpoint='/user/repos' if user['login'].lower()==owner.lower() else '/orgs/'+owner+'/repos'
            live=github('POST',endpoint,token,{'name':name,'description':s['description'],'private':s['private'],'auto_init':True})
            created={'id':live['id'],'full_name':live['full_name'],'url':live['html_url'],'default_branch':live['default_branch'],'base_sha':None,'complete':False}
            marker.write_text(json.dumps(created),encoding='utf-8')
            ref=github('GET',repo+'/git/ref/heads/'+urllib.parse.quote(live['default_branch'],safe=''),token)
            created['base_sha']=ref['object']['sha'];marker.write_text(json.dumps(created),encoding='utf-8')
        if created['base_sha'] is None:raise RuntimeError('Начальный SHA не сохранён. Проверьте созданный репозиторий вручную.')
        tree=[];items=sorted(snapshot['files'].items())
        for i,(path,content) in enumerate(items,1):
            progress(f'Загрузка файлов {i}/{len(items)}: {path}')
            blob=github('POST',repo+'/git/blobs',token,{'content':content,'encoding':'base64'})
            tree.append({'path':path,'mode':'100755' if path.endswith('.sh') else '100644','type':'blob','sha':blob['sha']})
        progress('Создание дерева и начального коммита')
        tree=github('POST',repo+'/git/trees',token,{'tree':tree})
        commit=github('POST',repo+'/git/commits',token,{'message':'Initial project import via Repo Browser Studio','tree':tree['sha'],'parents':[created['base_sha']]})
        branch=urllib.parse.quote(s['branch'],safe='')
        if s['branch']==created['default_branch']:
            current=github('GET',repo+'/git/ref/heads/'+branch,token)
            if current['object']['sha']!=created['base_sha']:raise RuntimeError('Удалённая ветка изменена. Обновление отменено без перезаписи.')
            github('PATCH',repo+'/git/refs/heads/'+branch,token,{'sha':commit['sha'],'force':False})
        else:
            github('POST',repo+'/git/refs',token,{'ref':'refs/heads/'+s['branch'],'sha':commit['sha']})
            github('PATCH',repo,token,{'default_branch':s['branch']})
        created['complete']=True;marker.write_text(json.dumps(created),encoding='utf-8')
        with LOCK:
            target.d['remote']={'id':created['id'],'owner':owner,'name':name,'branch':s['branch'],'sha':commit['sha'],'url':created['url'],'paths':sorted(snapshot['files']),'modes':{n:('100755' if n.endswith('.sh') else '100644') for n in snapshot['files']}}
            target.base=dict(snapshot['files']);target.save()
            JOB.update(state='done',progress='Репозиторий создан, файлы опубликованы.',url=created['url'])
    except Exception as e:
        message=str(e).replace(token,'[REDACTED]') if token else str(e)
        with LOCK:JOB.update(state='error',progress=message,url=created.get('url') if created else None)
    finally:token=None


def update_existing(snapshot,token,target):
    remote=snapshot['remote'];s=snapshot['settings'];repo='/repos/'+remote['owner']+'/'+remote['name'];branch=urllib.parse.quote(remote['branch'],safe='')
    try:
        if (s['owner'].lower(),s['name'].lower(),s['branch'])!=(remote['owner'].lower(),remote['name'].lower(),remote['branch']):raise ValueError('Для связанного проекта нельзя менять owner/name/ветку. Создайте копию в библиотеке.')
        live=github('GET',repo,token)
        if live['id']!=remote['id']:raise ValueError('Удалённый репозиторий имеет другой ID')
        if live['private']!=s['private']:raise ValueError('Изменение видимости через обновление не поддерживается')
        head=github('GET',repo+'/git/ref/heads/'+branch,token)['object']['sha']
        if head!=remote['sha']:raise ValueError('В GitHub появились новые коммиты. Обновление отменено. Сначала получите версию GitHub; локальные изменения сохранены.')
        if snapshot['files']==target.base:
            with LOCK:JOB.update(state='done',progress='Нет изменений файлов для публикации.',url=remote['url'])
            return
        if LIBRARY:LIBRARY.snapshot(LIBRARY.d['active'])
        parent=github('GET',repo+'/git/commits/'+head,token)
        items=[]
        for i,(path,content) in enumerate(sorted(snapshot['files'].items()),1):
            if target.base.get(path)==content:continue
            with LOCK:JOB['progress']=f'Обновление файлов {i}/{len(snapshot["files"])}: {path}'
            blob=github('POST',repo+'/git/blobs',token,{'content':content,'encoding':'base64'})
            items.append({'path':path,'mode':remote.get('modes',{}).get(path,'100755' if path.endswith('.sh') else '100644'),'type':'blob','sha':blob['sha']})
        for path in sorted(set(remote['paths'])-set(snapshot['files'])):
            items.append({'path':path,'mode':remote.get('modes',{}).get(path,'100644'),'type':'blob','sha':None})
        tree=github('POST',repo+'/git/trees',token,{'base_tree':parent['tree']['sha'],'tree':items})
        commit=github('POST',repo+'/git/commits',token,{'message':'Update via Repo Browser Studio','tree':tree['sha'],'parents':[head]})
        if github('GET',repo+'/git/ref/heads/'+branch,token)['object']['sha']!=head:raise ValueError('Ветка изменилась во время загрузки. Отправка отменена.')
        github('PATCH',repo+'/git/refs/heads/'+branch,token,{'sha':commit['sha'],'force':False})
        with LOCK:
            target.d['remote'].update(sha=commit['sha'],paths=sorted(snapshot['files']))
            target.base=dict(snapshot['files']);target.save()
            JOB.update(state='done',progress='Обновление опубликовано новым коммитом.',url=remote['url'])
    except Exception as e:
        with LOCK:JOB.update(state='error',progress=str(e).replace(token,'[REDACTED]') if token else str(e),url=remote.get('url'))
    finally:token=None

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def send(self,data,status=200,kind='application/json; charset=utf-8',download=None):
        if kind.startswith('application/json'):data=json.dumps(data,ensure_ascii=False).encode()
        elif isinstance(data,str):data=data.encode()
        self.send_response(status);self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('X-Frame-Options','DENY');self.send_header('Referrer-Policy','no-referrer')
        if kind.startswith('text/html'):self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; frame-src 'self' about:; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
        if download:self.send_header('Content-Disposition','attachment; filename="'+download+'"')
        self.end_headers();self.wfile.write(data)
    def auth(self):
        if self.headers.get('Host')!=HOST:raise ValueError('Неверный Host')
        origin=self.headers.get('Origin')
        if origin and origin!='http://'+HOST:raise ValueError('Запрос из другого источника запрещён')
        if not secrets.compare_digest(self.headers.get('X-Session',''),SESSION):raise ValueError('Сессия не найдена. Откройте полную ссылку из терминала.')
    def do_GET(self):
        try:
            if self.path=='/':
                if self.headers.get('Host')!=HOST:raise ValueError('Неверный Host')
                return self.send((Path(__file__).parent/'web/index.html').read_text(encoding='utf-8'),kind='text/html; charset=utf-8')
            self.auth();q=urllib.parse.urlsplit(self.path);params=urllib.parse.parse_qs(q.query)
            with LOCK:
                if q.path=='/api/paths':return self.send(PATHS.view())
                if q.path=='/api/state':return self.send(DRAFT.view())
                if q.path=='/api/library':return self.send(LIBRARY.view())
                if q.path=='/api/file':
                    n=path_ok(params['path'][0]);raw=base64.b64decode(DRAFT.d['files'][n]);text=text_of(raw)
                    old=text_of(base64.b64decode(DRAFT.base.get(n,''))) or ''
                    diff=''.join(difflib.unified_diff(old.splitlines(True),(text or '').splitlines(True),fromfile='исходный/'+n,tofile='черновик/'+n))
                    return self.send({'path':n,'text':text,'base64':DRAFT.d['files'][n],'diff':diff,'rendered':markdown(text or '') if n.lower().endswith('.md') else '<pre>'+html.escape(text or '[Двоичный файл]')+'</pre>'})
                if q.path=='/api/export':
                    b=io.BytesIO()
                    with zipfile.ZipFile(b,'w',zipfile.ZIP_DEFLATED) as z:
                        for n,raw in DRAFT.d['files'].items():z.writestr(n,base64.b64decode(raw))
                    return self.send(b.getvalue(),kind='application/zip',download=DRAFT.d['settings']['name']+'.zip')
            self.send({'error':'Не найдено'},404)
        except Exception as e:self.send({'error':str(e)},400)
    def do_POST(self):
        global DRAFT
        try:
            self.auth();length=int(self.headers.get('Content-Length','0'))
            if length<1 or length>60*1024*1024:raise ValueError('Недопустимый размер запроса')
            req=json.loads(self.rfile.read(length))
            with LOCK:
                if JOB['state']=='running':raise ValueError('Идёт публикация. Дождитесь завершения.')
                if self.path.startswith('/api/paths/'):
                    action=self.path.rsplit('/',1)[1]
                    if action=='workspace':
                        if req.get('confirm') is not True:raise ValueError('Подтвердите переключение библиотеки')
                        return self.send(PATHS.switch(req.get('path')))
                    if action=='import':return self.send(PATHS.import_folder(req.get('path')))
                    if action=='export':return self.send(PATHS.export_folder(req.get('path')))
                    raise ValueError('Неизвестная операция с путём')
                if self.path.startswith('/api/library/'):
                    action=self.path.rsplit('/',1)[1];key=req.get('id',LIBRARY.d['active'])
                    if action=='open':DRAFT=LIBRARY.open(key)
                    elif action=='new':DRAFT=LIBRARY.add(req['settings'])
                    elif action=='duplicate':
                        src=Draft(LIBRARY.work(key),None);settings=dict(src.d['settings']);settings['name']=req.get('name',settings['name']+'-copy');settings['private']=True;DRAFT=LIBRARY.add(settings,src.d['files'])
                    elif action=='rename':LIBRARY.rename(key,req['label'])
                    elif action=='archive':LIBRARY.archive(key,req.get('archived',True))
                    elif action=='restore':DRAFT=LIBRARY.restore(key)
                    elif action=='snapshot':LIBRARY.snapshot(key)
                    elif action in ('github','pull'):
                        token=req.get('token') or os.environ.get('GH_REPO_TOKEN','')
                        if not token:raise ValueError('Нужен GitHub token или GH_REPO_TOKEN')
                        try:
                            if action=='pull':
                                remote=DRAFT.d.get('remote')
                                if not remote:raise ValueError('Нет связи с GitHub')
                                if req.get('confirm')!=remote['owner']+'/'+remote['name']:raise ValueError('Подтвердите точное owner/name')
                                LIBRARY.snapshot(LIBRARY.d['active'])
                                settings,files,updated=download(sys.modules[__name__],remote['owner'],remote['name'],remote['branch'],token)
                                if updated['id']!=remote['id']:raise ValueError('ID репозитория изменился')
                                DRAFT.d={'settings':settings,'files':files,'remote':updated};DRAFT.base=dict(files);DRAFT.save()
                            else:
                                settings,files,remote=download(sys.modules[__name__],req['owner'],req['name'],req.get('branch',''),token)
                                DRAFT=LIBRARY.add(settings,files,remote)
                        except Exception as e:raise ValueError(str(e).replace(token,'[REDACTED]')) from None
                        finally:token=None;req.pop('token',None)
                    else:raise ValueError('Неизвестная операция библиотеки')
                    JOB.update(state='idle',progress='',url=None)
                    return self.send(DRAFT.view())
                backup=json.loads(json.dumps(DRAFT.d));base=dict(DRAFT.base)
                try:
                    if self.path=='/api/settings':
                        s=req['settings'];valid_settings(s);DRAFT.d['settings']=s
                    elif self.path=='/api/file':
                        n=path_ok(req['path'])
                        if req.get('delete'):DRAFT.d['files'].pop(n,None)
                        elif 'rename' in req:
                            new=path_ok(req['rename'])
                            if new in DRAFT.d['files']:raise ValueError('Файл с новым именем уже существует')
                            DRAFT.d['files'][new]=DRAFT.d['files'].pop(n)
                        else:DRAFT.d['files'][n]=base64.b64encode(req['text'].encode()).decode()
                    elif self.path=='/api/import':
                        for f in req['files']:
                            n=path_ok(f['path'])
                            if allowed(n):DRAFT.d['files'][n]=f['base64']
                    elif self.path=='/api/new':
                        s=req['settings'];valid_settings(s)
                        if LIBRARY:DRAFT=LIBRARY.add(s)
                        else:DRAFT.d={'settings':s,'files':{}};DRAFT.blank()
                        JOB.update(state='idle',progress='',url=None)
                    elif self.path=='/api/publish':
                        valid_settings(DRAFT.d['settings']);s=DRAFT.d['settings']
                        if not s['owner']:raise ValueError('Укажите владельца GitHub')
                        if req.get('digest')!=DRAFT.digest():raise ValueError('Черновик изменился. Просмотрите текущую версию и подтвердите снова.')
                        if req.get('confirm')!=s['owner']+'/'+s['name']:raise ValueError('Введите точное owner/name для подтверждения')
                        if not req.get('reviewed'):raise ValueError('Подтвердите просмотр файлов')
                        if not s['private'] and not req.get('public_ack'):raise ValueError('Подтвердите права и публичную публикацию')
                        if DRAFT.warnings():raise ValueError('Уберите потенциальные секреты из отмеченных файлов')
                        if not DRAFT.d['files']:raise ValueError('Проект пуст')
                        token=req.get('token') or os.environ.get('GH_REPO_TOKEN','')
                        if not token:raise ValueError('Нужен GitHub token или GH_REPO_TOKEN')
                        snapshot=json.loads(json.dumps(DRAFT.d));JOB.update(state='running',progress='Начало публикации',url=None)
                        threading.Thread(target=publish,args=(snapshot,token),daemon=True).start()
                        return self.send({'ok':True,'job':dict(JOB)})
                    else:raise ValueError('Неизвестная операция')
                    DRAFT.save()
                except Exception:
                    DRAFT.d=backup;DRAFT.base=base;raise
                self.send(DRAFT.view())
        except Exception as e:self.send({'error':str(e)},400)

def main():
    global DRAFT,SESSION,HOST,LIBRARY,PATHS
    ap=argparse.ArgumentParser(description='Локальный универсальный мастер создания GitHub-репозиториев')
    ap.add_argument('--source',type=Path,default=Path(__file__).parent/'templates'/'blank')
    ap.add_argument('--workspace',type=Path,default=None)
    ap.add_argument('--port',type=int,default=8765);ap.add_argument('--no-browser',action='store_true')
    a=ap.parse_args();root=Path(__file__).resolve().parent;config=root/'.repo_studio_paths.json'
    saved=Paths.read(config);workspace=a.workspace or Path(saved.get('workspace') or root/'workspace')
    LIBRARY=Library(workspace.expanduser().resolve(),a.source.expanduser().resolve(),sys.modules[__name__]);DRAFT=LIBRARY.active
    PATHS=Paths(sys.modules[__name__],config,LIBRARY.root,a.source.expanduser().resolve());SESSION=secrets.token_urlsafe(32)
    server=ThreadingHTTPServer(('127.0.0.1',a.port),Handler);HOST='127.0.0.1:'+str(server.server_port)
    url='http://'+HOST+'/#'+SESSION
    print('Repo Browser Studio 1.2 — только localhost\n'+url+'\nCtrl+C для остановки. Не закрывайте во время публикации.',flush=True)
    if not a.no_browser:
        try:webbrowser.open(url)
        except webbrowser.Error:pass
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()

if __name__=='__main__':main()
