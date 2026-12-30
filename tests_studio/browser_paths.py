import json,os,shutil,subprocess,sys,tempfile,urllib.request,urllib.error
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1];checks=[];errors=[]
with tempfile.TemporaryDirectory() as tmp:
 root=Path(tmp);app=root/'app';app.mkdir();(app/'web').mkdir()
 for name in ['repo_studio.py','library_support.py','path_support.py']:shutil.copy2(ROOT/name,app/name)
 shutil.copy2(ROOT/'web/index.html',app/'web/index.html')
 source=root/'Мой проект';source.mkdir();(source/'README.md').write_text('# Path import\n',encoding='utf-8');(source/'.env').write_text('PRIVATE=not-to-import')
 workspace=root/'Другая библиотека';export=root/'Экспорт'
 def start():
  p=subprocess.Popen([sys.executable,'-u',str(app/'repo_studio.py'),'--no-browser','--port','0'],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
  title=p.stdout.readline();url=p.stdout.readline().strip()
  if not url.startswith('http://'):raise RuntimeError(title+url+p.stderr.read())
  return p,url
 proc,url=start()
 try:
  base,session=url.split('#')
  try:urllib.request.urlopen(base+'api/paths');raise AssertionError('Unauthenticated access accepted')
  except urllib.error.HTTPError as e:assert e.code==400
  checks.append('paths_api_requires_session')
  with sync_playwright() as p:
   browser=p.chromium.launch(headless=True,args=['--no-sandbox']);page=browser.new_page(viewport={'width':1280,'height':900});page.on('pageerror',lambda e:errors.append(str(e)))
   page.goto(url);page.wait_for_function("()=>document.getElementById('status').textContent.includes('сохранено')")
   page.click('#pathsbutton');page.wait_for_selector('#pathsdialog[open]');page.fill('#sourcepath',str(source));page.click('#applysource');page.wait_for_function("()=>document.getElementById('pathsstatus').textContent.includes('Новая карточка')");assert page.locator('#name').input_value()=='imported-project';assert '.env' not in page.locator('#files').inner_text();checks.append('unicode_folder_import_new_card')
   page.locator('#pathsdialog details').nth(2).locator('summary').click();page.fill('#exportpath',str(export));page.click('#applyexport');page.wait_for_function("()=>document.getElementById('pathsstatus').textContent.includes('Сохранено')");assert (export/'README.md').read_text()=='# Path import\n';assert not (export/'.env').exists();checks.append('export_to_new_directory')
   page.fill('#exportpath',str(export));page.click('#applyexport');page.wait_for_function("()=>document.getElementById('pathsstatus').textContent.includes('уже существует')");checks.append('export_existing_directory_rejected')
   page.fill('#workspacepath',str(workspace));page.once('dialog',lambda dlg:dlg.accept());page.click('#applyworkspace');page.wait_for_function("()=>document.getElementById('pathsstatus').textContent.includes('Библиотека открыта')");assert (workspace/'library.json').exists();checks.append('workspace_switch_create')
   old=str(app/'workspace');page.select_option('#workspacerecent',old);page.once('dialog',lambda dlg:dlg.accept());page.click('#applyworkspace');page.wait_for_function("()=>document.getElementById('pathsstatus').textContent.includes('Библиотека открыта')");assert page.locator('#name').input_value()=='imported-project';checks.append('dropdown_history_restores_original_library')
   for width in [1440,1024,768,360]:
    page.set_viewport_size({'width':width,'height':900});assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1')
   checks.append('paths_dialog_responsive_1440_1024_768_360');browser.close()
 finally:proc.terminate();proc.wait(timeout=5)
 proc,url=start()
 try:
  base,session=url.split('#');req=urllib.request.Request(base+'api/paths',headers={'X-Session':session});data=json.load(urllib.request.urlopen(req));assert data['workspace']==str(app/'workspace');assert str(source) in data['history']['source'];checks.append('plain_command_restart_restores_paths')
 finally:proc.terminate();proc.wait(timeout=5)
assert not errors,errors
print(json.dumps({'checks':checks,'javascript_errors':errors},ensure_ascii=False,indent=2))
