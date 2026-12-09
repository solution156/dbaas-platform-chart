import os, pathlib, subprocess, tempfile, unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
class PackageCandidateTests(unittest.TestCase):
 def test_missing_approval_fails_without_package(self):
  self.assertTrue((ROOT/'ci/package_candidate.py').is_file(), 'packaging implementation missing')
  with tempfile.TemporaryDirectory() as d:
   result=subprocess.run(['python3',str(ROOT/'ci/package_candidate.py'),'--values',str(pathlib.Path(d)/'values.yaml'),'--bom',str(pathlib.Path(d)/'bom.yaml'),'--approved-bom-sha256','','--output',str(pathlib.Path(d)/'out')],capture_output=True,text=True,env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'})
   self.assertNotEqual(result.returncode,0);self.assertIn('package blocked:',result.stderr);self.assertFalse(list(pathlib.Path(d).rglob('*.tgz')))
 def test_refuses_fixture_values_before_package(self):
  with tempfile.TemporaryDirectory() as d:
   result=subprocess.run(['python3',str(ROOT/'ci/package_candidate.py'),'--values',str(ROOT/'fixtures/runtime-only.yaml'),'--bom',str(ROOT/'fixtures/runtime-only.yaml'),'--approved-bom-sha256','a'*64,'--output',str(pathlib.Path(d)/'out')],capture_output=True,text=True,env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'})
   self.assertNotEqual(result.returncode,0);self.assertIn('package blocked:',result.stderr);self.assertFalse(list(pathlib.Path(d).rglob('*.tgz')))
if __name__=='__main__':unittest.main()
