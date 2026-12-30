"""Local path management for Repo Browser Studio 1.2 (stdlib only)."""
import base64, json, os, secrets, shutil, sys, time
from pathlib import Path

class Paths:
    def __init__(self, studio, file, workspace, source):
        self.m=studio;self.file=Path(file);self.workspace=str(workspace);self.source=str(source)
        self.config=self.read(self.file)
        history=self.config.get('history')
        if not isinstance(history,dict):history={}
        for key,current in [('workspace',str(workspace)),('source',str(source)),('export',None)]:
            recent=history.get(key,[])
            if not isinstance(recent,list):recent=[]
            recent=[v for v in recent if isinstance(v,str)]
            history[key]=(([current]+[v for v in recent if v!=current]) if current else recent)[:12]
        self.config['history']=history
    @staticmethod
    def read(file):
        try:
            d=json.loads(Path(file).read_text(encoding='utf-8'))
            return d if isinstance(d,dict) else {}
        except (OSError,ValueError):return {}
    def resolve(self,value):
        if not isinstance(value,str) or not value.strip() or len(value)>4096 or any(ord(c)<32 for c in value):
            raise ValueError('Вставьте корректный путь к папке')
        value=value.strip()
        if len(value)>1 and value[0]==value[-1] and value[0] in ('"',"'"):value=value[1:-1]
        p=Path(os.path.expandvars(os.path.expanduser(value)))
        if not p.is_absolute():p=self.file.parent/p
        return p.resolve()
    def remember(self,kind,path):
        old=json.loads(json.dumps(self.config));d=self.config
        history=d.setdefault('history',{})
        recent=history.get(kind,[])
        if not isinstance(recent,list):recent=[]
        history[kind]=([str(path)]+[v for v in recent if isinstance(v,str) and v!=str(path)])[:12]
        d[kind]=str(path)
        try:self.m.atomic(self.file,d)
        except Exception:
            self.config=old
            raise ValueError('Не удалось сохранить настройки путей. Проверьте доступ к папке программы.') from None
    def view(self):
        name=self.m.DRAFT.d['settings']['name']
        return {'workspace':str(self.m.LIBRARY.root),'source':self.config.get('source',self.source),
          'export':str(Path.home()/(name+'-export-'+time.strftime('%Y%m%d-%H%M%S')+'-'+secrets.token_hex(2))),
          'history':self.config.get('history',{}),'config':str(self.file)}
    def switch(self,value):
        p=self.resolve(value)
        if p.exists() and not p.is_dir():raise ValueError('Путь библиотеки должен указывать на папку')
        if p==self.m.LIBRARY.root:return self.m.DRAFT.view()
        # Do not silently replace folders which are not library locations.
        if p.exists() and any(p.iterdir()) and not (p/'library.json').is_file() and not (p/'draft.json').is_file():
            raise ValueError('Папка непустая и не содержит библиотеки. Укажите пустую папку или существующую workspace.')
        self.m.DRAFT.save()
        lib=self.m.Library(p,Path(self.source),self.m)
        self.remember('workspace',p)
        self.m.LIBRARY=lib;self.m.DRAFT=lib.active;self.workspace=str(p)
        self.m.JOB.update(state='idle',progress='',url=None)
        return self.m.DRAFT.view()
    def import_folder(self,value):
        source=self.resolve(value)
        if not source.is_dir():raise ValueError('Папка проекта не найдена')
        lib=self.m.LIBRARY.root
        if source==lib or lib in source.parents or source in lib.parents:
            raise ValueError('Выберите папку исходников вне каталога библиотеки')
        files={};total=0;skipped=0
        for root,dirs,names in os.walk(source,followlinks=False):
            parent=Path(root)
            keep=[]
            for d in dirs:
                n=(parent/d).relative_to(source).as_posix()
                if (parent/d).is_symlink() or not self.m.allowed(n):skipped+=1
                else:keep.append(d)
            dirs[:]=keep
            for n in sorted(names):
                p=parent/n;rel=p.relative_to(source).as_posix()
                if p.is_symlink() or not p.is_file() or not self.m.allowed(rel):skipped+=1;continue
                self.m.path_ok(rel)
                size=p.stat().st_size
                if size>self.m.MAX_FILE:raise ValueError('Файл больше 8 МиБ: '+rel)
                if total+size>self.m.MAX_TOTAL:raise ValueError('Папка больше 40 МиБ (после исключений)')
                with p.open('rb') as f:raw=f.read(self.m.MAX_FILE+1)
                if len(raw)>self.m.MAX_FILE:raise ValueError('Файл больше 8 МиБ: '+rel)
                total+=len(raw)
                if total>self.m.MAX_TOTAL:raise ValueError('Папка больше 40 МиБ')
                files[rel]=base64.b64encode(raw).decode()
                if len(files)>1200:raise ValueError('Больше 1200 файлов')
        if not files:raise ValueError('Нет подходящих файлов для импорта')
        name=__import__('re').sub('[^A-Za-z0-9_.-]+','-',source.name).strip('.-')[:100] or 'imported-project'
        settings={'name':name,'owner':'','description':'Импорт локальной папки','private':True,'branch':'main'}
        self.remember('source',source)
        self.m.DRAFT=self.m.LIBRARY.add(settings,files)
        self.m.JOB.update(state='idle',progress='',url=None)
        return {'state':self.m.DRAFT.view(),'path':str(source),'skipped':skipped}
    def export_folder(self,value):
        # Never merge into an existing directory or overwrite any user files.
        dest=self.resolve(value);lib=self.m.LIBRARY.root
        if dest==lib or lib in dest.parents:raise ValueError('Экспорт внутри библиотеки запрещён')
        if dest.exists():raise ValueError('Папка уже существует. Для экспорта укажите НОВУЮ папку.')
        if not dest.parent.is_dir():raise ValueError('Родительская папка не существует. Создайте её или укажите другой путь.')
        self.m.DRAFT.save();self.m.DRAFT.validate();dest.mkdir(exist_ok=False)
        try:
            for n,b in self.m.DRAFT.d['files'].items():
                self.m.path_ok(n);p=dest/n;p.parent.mkdir(parents=True,exist_ok=True)
                with p.open('xb') as f:f.write(base64.b64decode(b,validate=True))
            self.remember('export',dest)
        except Exception:
            shutil.rmtree(dest);raise
        return {'path':str(dest),'count':len(self.m.DRAFT.d['files'])}
