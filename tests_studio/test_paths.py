import importlib.util,sys,tempfile,unittest,base64,json,os
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
spec=importlib.util.spec_from_file_location('paths_test_studio',ROOT/'repo_studio.py');m=importlib.util.module_from_spec(spec);sys.modules[spec.name]=m;spec.loader.exec_module(m)
class PathTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.source=self.root/'исходники';self.source.mkdir();(self.source/'README.md').write_text('# Demo',encoding='utf-8')
  m.LIBRARY=m.Library(self.root/'library',None,m);m.DRAFT=m.LIBRARY.active;m.JOB.update(state='idle',progress='',url=None)
  self.paths=m.Paths(m,self.root/'.repo_studio_paths.json',m.LIBRARY.root,self.source)
 def tearDown(self):self.tmp.cleanup()
 def test_resolve_quotes_relative(self):self.assertEqual(self.paths.resolve('"исходники"'),self.source)
 def test_resolve_home(self):self.assertEqual(self.paths.resolve('~/test'),Path.home()/'test')
 def test_bad_input(self):
  for v in ['',None,'a\nb']:
   with self.assertRaises(ValueError):self.paths.resolve(v)
 def test_import_separate_safe(self):
  old=m.LIBRARY.d['active'];(self.source/'.env').write_text('SECRET=x');(self.source/'.git').mkdir();(self.source/'.git/x').write_text('git');(self.source/'linked').symlink_to(self.source/'README.md')
  response=self.paths.import_folder(str(self.source));self.assertNotEqual(old,m.LIBRARY.d['active']);self.assertEqual(set(m.DRAFT.d['files']),{'README.md'});self.assertEqual(response['skipped'],3);self.assertEqual(len(m.LIBRARY.d['entries']),2)
 def test_import_missing_unchanged(self):
  before=m.DRAFT.digest()
  with self.assertRaises(ValueError):self.paths.import_folder(str(self.root/'missing'))
  self.assertEqual(before,m.DRAFT.digest())
 def test_import_library_rejected(self):
  with self.assertRaises(ValueError):self.paths.import_folder(str(m.LIBRARY.root))
 def test_oversize_rejected(self):
  with (self.source/'big').open('wb') as f:f.truncate(m.MAX_FILE+1)
  with self.assertRaises(ValueError):self.paths.import_folder(str(self.source))
  self.assertEqual(len(m.LIBRARY.d['entries']),1)
 def test_export_no_overwrite(self):
  self.paths.import_folder(str(self.source));dest=self.root/'result';result=self.paths.export_folder(str(dest));self.assertEqual(result['count'],1);self.assertEqual((dest/'README.md').read_text(),'# Demo')
  with self.assertRaises(ValueError):self.paths.export_folder(str(dest))
  self.assertEqual((dest/'README.md').read_text(),'# Demo')
 def test_export_library_rejected(self):
  with self.assertRaises(ValueError):self.paths.export_folder(str(m.LIBRARY.root/'result'))
 def test_switch_preserves_and_restores(self):
  old=m.LIBRARY.root;key=m.LIBRARY.d['active'];self.paths.switch(str(self.root/'second'));self.assertEqual(json.loads(self.paths.file.read_text())['workspace'],str(self.root/'second'));self.paths.switch(str(old));self.assertEqual(m.LIBRARY.d['active'],key)
 def test_switch_unknown_nonempty(self):
  old=m.LIBRARY.root
  with self.assertRaises(ValueError):self.paths.switch(str(self.source))
  self.assertEqual(m.LIBRARY.root,old)
 def test_history_limit(self):
  for i in range(16):self.paths.remember('export',self.root/str(i))
  self.assertEqual(len(self.paths.config['history']['export']),12)
if __name__=='__main__':unittest.main()
