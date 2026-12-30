import json,re,subprocess,sys,tempfile,urllib.parse
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
results=[];errors=[]
def record(name):results.append(name)
with tempfile.TemporaryDirectory() as d:
 p=subprocess.Popen([sys.executable,str(ROOT/'repo_studio.py'),'--workspace',d,'--port','0','--no-browser'],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf-8')
 try:
  line=p.stdout.readline();url=p.stdout.readline().strip();assert url.startswith('http://127.0.0.1:')
  session=urllib.parse.urlsplit(url).fragment;base=url.split('/#')[0]
  with sync_playwright() as pw:
   browser=pw.chromium.launch(headless=True,args=['--no-sandbox']);page=browser.new_page(viewport={'width':1600,'height':1000});page.on('pageerror',lambda e:errors.append(str(e)))
   page.goto(url);page.wait_for_function("()=>document.getElementById('text').value.includes('new-project')")
   frame=page.frame_locator('#preview');frame.locator('body').wait_for();assert 'new-project' in frame.locator('body').inner_text();record('initial_repository_preview')
   page.locator('#text').fill('# Browser check\n\n**Привет**\n\n|a|b|\n|--|--|\n|1|2|\n\n<script>window.pwned=1</script>')
   page.locator('#save').click();page.wait_for_function("()=>document.getElementById('status').textContent.includes('сохранено')")
   frame.locator('h1').filter(has_text='Browser check').wait_for();assert frame.locator('strong').filter(has_text='Привет').count()>0;assert frame.locator('table').count()>0;assert '<script>window.pwned=1</script>' in frame.locator('body').inner_text();assert not page.evaluate('window.pwned');record('edit_save_markdown_table_xss_escaping')
   page.locator('#mode').select_option('diff');assert '+# Browser check' in page.locator('#diff').inner_text();page.locator('#mode').select_option('edit');record('diff_view')
   with page.expect_popup() as popped:page.locator('#popup').click()
   popup=popped.value;popup.wait_for_load_state();assert 'Browser check' in popup.locator('body').inner_text();record('separate_live_preview_window')
   page.locator('#text').fill('# Updated live preview');page.locator('#save').click();popup.locator('h1').filter(has_text='Updated live preview').wait_for();record('separate_window_updates')
   page.locator('#owner').fill('tester');page.locator('#name').fill('preview-test');page.locator('#publish').click();page.locator('#publishdialog').wait_for(state='visible');assert 'tester/preview-test' in page.locator('#review').inner_text();record('final_review_dialog')
   page.locator('#confirm').fill('wrong/repository');page.locator('#reviewed').check();page.locator('#send').click();page.wait_for_function("()=>document.getElementById('job').textContent.includes('точное')");record('publication_requires_exact_confirmation');page.locator('#cancelpub').click()
   with page.expect_download() as dl:page.locator('#export').click()
   download=dl.value;assert download.suggested_filename=='preview-test.zip';record('export_download')
   for width in [1440,1024,768,360]:
    page.set_viewport_size({'width':width,'height':900});assert not page.evaluate('document.documentElement.scrollWidth>innerWidth+1'),width
   record('responsive_1440_1024_768_360')
   state=page.evaluate("async()=>await (await fetch('/api/state',{headers:{'X-Session':sessionStorage.getItem('repo-session')}})).json()") if False else None
   assert not errors,errors
   browser.close()
 finally:
  p.terminate();p.wait(timeout=10)
print(json.dumps({'checks':results,'javascript_errors':errors},ensure_ascii=False,indent=2))
(ROOT/'BROWSER_VALIDATION.json').write_text(json.dumps({'checks':results,'javascript_errors':errors},ensure_ascii=False,indent=2),encoding='utf-8')
