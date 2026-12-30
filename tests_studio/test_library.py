import base64,importlib.util,json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
spec=importlib.util.spec_from_file_location('library_test_studio',ROOT/'repo_studio.py');m=importlib.util.module_from_spec(spec);sys.modules[spec.name]=m;spec.loader.exec_module(m)
enc=lambda s:base64.b64encode(s.encode()).decode()
class LibraryTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.lib=m.Library(self.root,None,m);m.LIBRARY=self.lib;m.DRAFT=self.lib.active;m.JOB.update(state='idle',progress='',url=None)
 def tearDown(self):m.LIBRARY=None;self.tmp.cleanup()
 def settings(self,name='second'):return {**m.DRAFT.d['settings'],'name':name}
 def test_new_keeps_old(self):
  key=self.lib.d['active'];before=self.lib.active.digest();self.lib.add(self.settings());self.assertEqual(len(self.lib.view()['entries']),2);self.assertEqual(self.lib.open(key).digest(),before)
 def test_restart(self):
  self.lib.add(self.settings());again=m.Library(self.root,None,m);self.assertEqual(again.d['active'],self.lib.d['active']);self.assertEqual(len(again.view()['entries']),2)
 def test_migration(self):
  root=self.root/'old';d=m.Draft(root,None);digest=d.digest();lib=m.Library(root,None,m);self.assertEqual(lib.active.digest(),digest);self.assertTrue((root/'draft.json').exists())
 def test_rename_and_archive(self):
  old=self.lib.d['active'];self.lib.add(self.settings());self.lib.rename(old,'Рабочий');self.lib.archive(old,True)
  with self.assertRaises(ValueError):self.lib.open(old)
  self.lib.archive(old,False);self.lib.open(old);self.assertEqual(self.lib.entry(old)['label'],'Рабочий')
 def test_active_archive_blocked(self):
  with self.assertRaises(ValueError):self.lib.archive(self.lib.d['active'],True)
 def test_invalid_id(self):
  with self.assertRaises(ValueError):self.lib.work('../../bad')
 def test_snapshot_restore(self):
  key=self.lib.d['active'];before=self.lib.active.d['files'].copy();self.lib.snapshot(key);self.lib.active.d['files']['x']=enc('new');self.lib.active.save();d=self.lib.restore(key);self.assertEqual(d.d['files'],before);self.assertTrue((d.work/'before_restore.json').exists())
 def test_snapshot_limit(self):
  for _ in range(24):self.lib.snapshot(self.lib.d['active'])
  self.assertEqual(self.lib.view()['entries'][0]['backups'],20)
 def test_restore_preserves_live_baseline(self):
  d=self.lib.active;d.d['files']={'x':enc('old')};d.base=dict(d.d['files']);d.d['remote']={'sha':'old'};d.save();self.lib.snapshot(self.lib.d['active']);d.d['files']={'x':enc('remote')};d.base=dict(d.d['files']);d.d['remote']={'sha':'new'};d.save();d=self.lib.restore(self.lib.d['active']);self.assertEqual(d.d['remote']['sha'],'new');self.assertEqual(d.base['x'],enc('remote'));self.assertEqual(d.d['files']['x'],enc('old'))
 def prepare_update(self):
  d=m.DRAFT;d.d['settings'].update(owner='tester',name='demo');d.d['files']={'a':enc('new')};d.base={'a':enc('old'),'removed':enc('delete')};d.d['remote']={'id':12,'owner':'tester','name':'demo','branch':'main','sha':'head','paths':['a','removed'],'url':'https://github.com/tester/demo','modes':{},'skipped':['.env']};d.save();self.calls=[]
 def fake(self,method,path,token,data=None):
  self.calls.append((method,path,data))
  if path=='/repos/tester/demo':return {'id':12,'private':True}
  if '/git/ref/heads/' in path:return {'object':{'sha':'head'}}
  if '/git/commits/head' in path:return {'tree':{'sha':'oldtree'}}
  if path.endswith('/git/blobs'):return {'sha':'blob'}
  if path.endswith('/git/trees'):return {'sha':'tree'}
  if path.endswith('/git/commits'):return {'sha':'newhead'}
  return {}
 def test_update_add_modify_delete(self):
  self.prepare_update()
  with patch.object(m,'github',side_effect=self.fake):m.publish(json.loads(json.dumps(m.DRAFT.d)),'mock')
  self.assertEqual(m.JOB['state'],'done');self.assertEqual(m.DRAFT.d['remote']['sha'],'newhead');tree=next(x[2] for x in self.calls if x[0]=='POST' and x[1].endswith('/git/trees'));self.assertEqual(tree['base_tree'],'oldtree');self.assertIn({'path':'removed','mode':'100644','type':'blob','sha':None},tree['tree']);self.assertNotIn('.env',[x['path'] for x in tree['tree']]);self.assertFalse(next(x[2]['force'] for x in self.calls if x[0]=='PATCH'))
 def test_remote_conflict_blocks_writes(self):
  self.prepare_update();m.DRAFT.d['remote']['sha']='stale'
  with patch.object(m,'github',side_effect=self.fake):m.publish(json.loads(json.dumps(m.DRAFT.d)),'mock')
  self.assertEqual(m.JOB['state'],'error');self.assertFalse(any(x[0]!='GET' for x in self.calls))
 def test_noop(self):
  self.prepare_update();m.DRAFT.d['files']=dict(m.DRAFT.base)
  with patch.object(m,'github',side_effect=self.fake):m.publish(json.loads(json.dumps(m.DRAFT.d)),'mock')
  self.assertEqual(m.JOB['state'],'done');self.assertFalse(any(x[0]!='GET' for x in self.calls))
 def test_target_change_blocked(self):
  self.prepare_update();m.DRAFT.d['settings']['name']='other'
  with patch.object(m,'github',side_effect=self.fake):m.publish(json.loads(json.dumps(m.DRAFT.d)),'mock')
  self.assertEqual(m.JOB['state'],'error');self.assertEqual(self.calls,[])
 def test_download(self):
  def fake(method,path,token,data=None):
   if path=='/repos/tester/demo':return {'id':12,'private':True,'default_branch':'main','description':None,'html_url':'https://github.com/tester/demo'}
   if '/git/ref/' in path:return {'object':{'sha':'head'}}
   if '/git/commits/' in path:return {'tree':{'sha':'tree'}}
   if '/git/trees/' in path:return {'tree':[{'path':'README.md','type':'blob','mode':'100644','sha':'b','size':4},{'path':'.env','type':'blob','mode':'100644','sha':'s','size':4}]}
   return {'content':enc('test'),'encoding':'base64'}
  with patch.object(m,'github',side_effect=fake):s,f,remote=m.download(m,'tester','demo','','mock')
  self.assertEqual(list(f),['README.md']);self.assertEqual(remote['skipped'],['.env']);self.assertEqual(remote['sha'],'head')
 def test_truncated_import_rejected(self):
  def fake(method,path,token,data=None):
   if path=='/repos/tester/demo':return {'id':12,'private':True,'default_branch':'main','html_url':'https://github.com/tester/demo'}
   if '/git/ref/' in path:return {'object':{'sha':'h'}}
   if '/git/commits/' in path:return {'tree':{'sha':'t'}}
   return {'truncated':True}
  with patch.object(m,'github',side_effect=fake),self.assertRaises(ValueError):m.download(m,'tester','demo','','mock')
if __name__=='__main__':unittest.main()
