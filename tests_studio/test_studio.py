import base64,importlib.util,io,json,tempfile,threading,unittest,urllib.request,urllib.error,zipfile
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('studio',ROOT/'repo_studio.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class CoreTests(unittest.TestCase):
 def test_paths(self):
  for p in ['../x','/tmp/x','a/../b','.git/config','a\\b','','.','a//b']:
   with self.subTest(p=p),self.assertRaises(ValueError):m.path_ok(p)
  self.assertEqual(m.path_ok('.github/workflows/check.yml'),'.github/workflows/check.yml')
 def test_filters(self):
  for n in ['.env','.env.prod','x/id_rsa','logs/x','a.pem','.git/config','__pycache__/x.pyc']:self.assertFalse(m.allowed(n))
  self.assertTrue(m.allowed('README.md'))
 def test_markdown_escape(self):
  h=m.markdown('# Title\n<script>alert(1)</script>\n[x](javascript:alert)\n**bold**\n```\n<test>\n```')
  self.assertNotIn('<script>',h);self.assertNotIn('href="javascript:',h);self.assertIn('<strong>bold</strong>',h);self.assertIn('&lt;test&gt;',h)
 def test_tables(self):self.assertIn('<table>',m.markdown('|a|b|\n|--|--|\n|1|2|'))
 def test_settings(self):
  s={'owner':'user','name':'test','private':True,'branch':'main','description':''};m.valid_settings(s)
  for key,val in [('branch','../main'),('name','../repo'),('private','false')]:
   with self.subTest(key=key),self.assertRaises(ValueError):m.valid_settings({**s,key:val})
 def test_persistence(self):
  with tempfile.TemporaryDirectory() as d:
   x=m.Draft(Path(d),None);x.d['files']['README.md']=base64.b64encode('Привет'.encode()).decode();x.save();self.assertEqual(m.text_of(base64.b64decode(m.Draft(Path(d),None).d['files']['README.md'])),'Привет')
 def test_conflict(self):
  with tempfile.TemporaryDirectory() as d:
   x=m.Draft(Path(d),None);x.d['files']['a']='';x.d['files']['a/b']=''
   with self.assertRaises(ValueError):x.validate()
 def test_secrets(self):
  with tempfile.TemporaryDirectory() as d:
   x=m.Draft(Path(d),None);x.d['files']['x']=base64.b64encode(('ghp_'+'a'*30).encode()).decode();self.assertIn('x',x.warnings())
 def test_binary(self):self.assertIsNone(m.text_of(b'\x00\xff'))
 def test_digest(self):
  with tempfile.TemporaryDirectory() as d:
   x=m.Draft(Path(d),None);a=x.digest();x.d['settings']['name']='other';self.assertNotEqual(a,x.digest())
class HTTPTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.temp=tempfile.TemporaryDirectory();m.DRAFT=m.Draft(Path(cls.temp.name),ROOT/'templates'/'blank');m.SESSION='test-session';m.JOB.update(state='idle',progress='',url=None)
  cls.server=m.ThreadingHTTPServer(('127.0.0.1',0),m.Handler);m.HOST='127.0.0.1:'+str(cls.server.server_port);cls.url='http://'+m.HOST;threading.Thread(target=cls.server.serve_forever,daemon=True).start()
 @classmethod
 def tearDownClass(cls):cls.server.shutdown();cls.server.server_close();cls.temp.cleanup()
 def request(self,path,body=None,headers=None):
  h={'X-Session':m.SESSION,'Content-Type':'application/json'};h.update(headers or {});req=urllib.request.Request(self.url+path,data=None if body is None else json.dumps(body).encode(),headers=h)
  try:
   with urllib.request.urlopen(req) as r:return r.status,r.read()
  except urllib.error.HTTPError as e:return e.code,e.read()
 def test_state(self):
  code,b=self.request('/api/state');self.assertEqual(code,200);self.assertIn('README.md',[f['path'] for f in json.loads(b)['files']])
 def test_auth(self):self.assertEqual(self.request('/api/state',headers={'X-Session':'bad'})[0],400)
 def test_origin(self):self.assertEqual(self.request('/api/state',headers={'Origin':'https://evil.example'})[0],400)
 def test_host(self):self.assertEqual(self.request('/api/state',headers={'Host':'evil.example'})[0],400)
 def test_edit_and_diff(self):
  self.assertEqual(self.request('/api/file',{'path':'docs/test.md','text':'# Проверка'})[0],200)
  code,b=self.request('/api/file?path=docs/test.md');d=json.loads(b);self.assertIn('Проверка',d['rendered']);self.assertIn('+# Проверка',d['diff'])
 def test_export(self):
  code,b=self.request('/api/export');self.assertEqual(code,200)
  with zipfile.ZipFile(io.BytesIO(b)) as z:self.assertIn('README.md',z.namelist());self.assertIsNone(z.testzip())
 def test_publish_requires_owner(self):self.assertEqual(self.request('/api/publish',{'reviewed':True})[0],400)
 def test_transaction_rollback(self):
  before=m.DRAFT.digest();self.assertEqual(self.request('/api/import',{'files':[{'path':'nice','base64':'***bad***'}]})[0],400);self.assertEqual(before,m.DRAFT.digest())
 def test_filter_import(self):
  self.request('/api/import',{'files':[{'path':'.env','base64':base64.b64encode(b'SECRET=x').decode()}]});self.assertNotIn('.env',m.DRAFT.d['files'])
 def test_review_digest(self):
  self.request('/api/settings',{'settings':{**m.DRAFT.d['settings'],'owner':'tester'}})
  code,b=self.request('/api/publish',{'digest':'outdated','confirm':'tester/new-project','reviewed':True});self.assertEqual(code,400);self.assertIn('Черновик изменился',json.loads(b)['error'])
class PublishTests(unittest.TestCase):
 def run_mock(self,branch='main',fail_at=None):
  with tempfile.TemporaryDirectory() as d:
   m.DRAFT=m.Draft(Path(d),None);snap=json.loads(json.dumps(m.DRAFT.d));snap['settings'].update(owner='tester',name='demo',branch=branch);calls=[]
   def fake(method,path,token,data=None):
    calls.append((method,path,data))
    if fail_at and fail_at(method,path):raise RuntimeError('mock network failure')
    if path=='/user':return {'login':'tester'}
    if path=='/user/repos':return {'id':12,'full_name':'tester/demo','html_url':'https://github.com/tester/demo','default_branch':'main'}
    if '/git/ref/heads/' in path:return {'object':{'sha':'base'}}
    if path.endswith('/git/blobs'):return {'sha':'blob'}
    if path.endswith('/git/trees'):return {'sha':'tree'}
    if path.endswith('/git/commits'):return {'sha':'commit'}
    return {}
   with patch.object(m,'github',side_effect=fake):m.publish(snap,'local-mock-token')
   return dict(m.JOB),calls,json.loads((Path(d)/'created_repository.json').read_text())
 def test_full_publication_mock(self):
  job,calls,marker=self.run_mock();self.assertEqual(job['state'],'done');self.assertTrue(marker['complete']);ref=[c for c in calls if c[0]=='PATCH' and '/git/refs/' in c[1]][0];self.assertFalse(ref[2]['force'])
 def test_custom_branch_mock(self):
  job,calls,marker=self.run_mock('release/one');self.assertEqual(job['state'],'done');self.assertTrue(any(c[0]=='POST' and c[1].endswith('/git/refs') for c in calls));self.assertTrue(any(c[0]=='PATCH' and c[2].get('default_branch')=='release/one' for c in calls))
 def test_partial_failure_mock(self):
  job,calls,marker=self.run_mock(fail_at=lambda method,path:path.endswith('/git/blobs'));self.assertEqual(job['state'],'error');self.assertFalse(marker['complete']);self.assertEqual(job['url'],'https://github.com/tester/demo')
if __name__=='__main__':unittest.main(verbosity=2)
