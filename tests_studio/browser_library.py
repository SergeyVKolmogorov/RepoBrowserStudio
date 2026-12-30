import base64,importlib.util,json,sys,tempfile,threading
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
spec=importlib.util.spec_from_file_location('browser_library_studio',ROOT/'repo_studio.py');m=importlib.util.module_from_spec(spec);sys.modules[spec.name]=m;spec.loader.exec_module(m)
enc=lambda s:base64.b64encode(s.encode()).decode();remote={'head':'h1','files':{'README.md':enc('# Remote demo\n'),'gone.txt':enc('delete me')}};calls=[];checks=[];errors=[]
def github(method,path,token,data=None):
 calls.append((method,path,data))
 if path=='/repos/tester/demo':return {'id':42,'private':True,'default_branch':'main','description':'Demo','html_url':'https://github.com/tester/demo'}
 if '/git/ref/heads/' in path:return {'object':{'sha':remote['head']}}
 if method=='GET' and '/git/commits/' in path:return {'tree':{'sha':'tree'}}
 if method=='GET' and '/git/trees/' in path:return {'tree':[{'path':n,'type':'blob','mode':'100644','sha':n,'size':len(base64.b64decode(b))} for n,b in remote['files'].items()]}
 if method=='GET' and '/git/blobs/' in path:return {'encoding':'base64','content':remote['files'][path.split('/git/blobs/')[1]]}
 if method=='POST' and path.endswith('/git/blobs'):return {'sha':'newblob'}
 if method=='POST' and path.endswith('/git/trees'):return {'sha':'newtree'}
 if method=='POST' and path.endswith('/git/commits'):return {'sha':'h2'}
 if method=='PATCH' and '/git/refs/heads/' in path:remote['head']=data['sha'];return {}
 raise ValueError('Unexpected mock call '+method+' '+path)
m.github=github
with tempfile.TemporaryDirectory() as d:
 m.LIBRARY=m.Library(Path(d),ROOT/'templates'/'blank',m);m.DRAFT=m.LIBRARY.active;m.SESSION='browser-library-session';m.JOB.update(state='idle',progress='',url=None)
 server=m.ThreadingHTTPServer(('127.0.0.1',0),m.Handler);m.HOST='127.0.0.1:'+str(server.server_port);threading.Thread(target=server.serve_forever,daemon=True).start()
 try:
  with sync_playwright() as pw:
   browser=pw.chromium.launch(headless=True,args=['--no-sandbox']);page=browser.new_page(viewport={'width':1440,'height':1000});page.on('pageerror',lambda e:errors.append(str(e)));page.goto('http://'+m.HOST+'/#'+m.SESSION);page.wait_for_function("()=>document.getElementById('text').value.includes('new-project')")
   page.click('#library');page.wait_for_selector('#libcards section');assert page.locator('#libcards section').count()==1;checks.append('library_initial_project')
   page.click('#libclose')
   def new_dialog(dlg):dlg.accept('second-project' if dlg.type=='prompt' else None)
   page.on('dialog',new_dialog);page.click('#new');page.wait_for_function("()=>document.getElementById('name').value==='second-project'");page.remove_listener('dialog',new_dialog);page.click('#library');page.wait_for_function("()=>document.querySelectorAll('#libcards section').length===2");checks.append('new_project_preserves_first')
   page.locator('[data-action=snapshot]').last.click();page.wait_for_function("()=>document.getElementById('libcards').textContent.includes('снимков: 1')");page.click('#libclose');page.fill('#text','# Edited second');page.click('#save');page.wait_for_function("()=>document.getElementById('status').textContent.includes('сохранено')");page.click('#library');page.once('dialog',lambda dlg:dlg.accept());page.click('[data-action=restore]');page.wait_for_function("()=>document.getElementById('text').value.includes('# second-project')");checks.append('manual_snapshot_and_restore')
   page.click('#library');page.locator('[data-action=open]').first.click();page.wait_for_function("()=>document.getElementById('name').value==='new-project'");page.click('#library');page.once('dialog',lambda dlg:dlg.accept());page.locator('[data-action=archive]').last.click();page.wait_for_function("()=>document.querySelectorAll('#libcards section').length===1");page.check('#libarchived');page.wait_for_selector('[data-action=unarchive]');page.click('[data-action=unarchive]');page.wait_for_selector('[data-action=archive]');checks.append('switch_archive_unarchive')
   page.click('#libgithub');page.fill('#connectowner','tester');page.fill('#connectname','demo');page.fill('#connecttoken','mock-token');page.click('#connectsend');page.wait_for_function("()=>document.getElementById('text').value.includes('Remote demo')");assert page.locator('#connecttoken').input_value()=='';checks.append('github_import_mock')
   page.fill('#text','# Updated remote');page.click('#save');page.click('#publish');page.wait_for_selector('#publishdialog[open]');assert page.locator('#send').inner_text()=='Отправить обновление';page.check('#reviewed');page.fill('#confirm','tester/demo');page.fill('#token','mock-token');page.click('#send');page.wait_for_function("()=>document.getElementById('job').textContent.includes('новым коммитом')");assert remote['head']=='h2';assert all(not (method=='PATCH' and data.get('force')) for method,path,data in calls);checks.append('existing_repository_update_mock')
   page.click('#cancelpub');remote['head']='h3';remote['files']['README.md']=enc('# New from GitHub');page.fill('#text','# My local conflict');page.click('#save');page.click('#publish');page.check('#reviewed');page.fill('#confirm','tester/demo');page.fill('#token','mock-token');page.click('#send');page.wait_for_function("()=>document.getElementById('job').textContent.includes('новые коммиты')");assert page.locator('#text').input_value()=='# My local conflict';checks.append('conflict_keeps_local_changes')
   page.click('#cancelpub');page.click('#pullremote');page.fill('#connectconfirm','tester/demo');page.fill('#connecttoken','mock-token');page.click('#connectsend');page.wait_for_function("()=>document.getElementById('text').value.includes('New from GitHub')");page.click('#library');page.wait_for_selector('[data-action=restore]');page.once('dialog',lambda dlg:dlg.accept());page.click('[data-action=restore]');page.wait_for_function("()=>document.getElementById('text').value.includes('My local conflict')");assert m.DRAFT.d['remote']['sha']=='h3';assert m.DRAFT.base['README.md']==enc('# New from GitHub');checks.append('pull_backup_and_restore_mock')
   for width in (1440,1024,768,360):
    page.set_viewport_size({'width':width,'height':1000});page.click('#library');page.wait_for_selector('#librarydialog[open]');assert page.evaluate('document.documentElement.scrollWidth<=innerWidth');assert page.locator('#librarydialog').evaluate('(e)=>e.scrollWidth<=e.clientWidth+2');page.click('#libclose')
   checks.append('library_responsive_1440_1024_768_360');browser.close()
 finally:server.shutdown();server.server_close()
assert not errors,errors
print(json.dumps({'checks':checks,'javascript_errors':errors,'github_api':'mock only'},ensure_ascii=False,indent=2))
