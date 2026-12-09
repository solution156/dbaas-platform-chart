import hashlib, pathlib, subprocess, tempfile, unittest, yaml

ROOT=pathlib.Path(__file__).resolve().parents[1]
class OfflineProfiles(unittest.TestCase):
 def render(self,chart,profile,image):
  raw=subprocess.check_output(['helm','template','platform',str(chart),'-n','dbaas-system','-f',str(ROOT/'fixtures'/f'{profile}.yaml'),'--set-string','clusterWorker.image='+image],text=True)
  return raw,[o for o in yaml.safe_load_all(raw) if o]
 def test_worker_a_to_b_does_not_change_runtime_only_and_package_once(self):
  a='registry.invalid/example/worker@sha256:'+'a'*64
  b='registry.invalid/example/worker@sha256:'+'b'*64
  ra,_=self.render(ROOT,'runtime-only',a);rb,_=self.render(ROOT,'runtime-only',b)
  self.assertEqual(ra,rb,'worker release modified runtime-only resources')
  for image in (a,b):
   _,objs=self.render(ROOT,'postgresql-pilot',image)
   workers=[c for obj in objs if obj.get('kind')=='Deployment' for c in obj['spec']['template']['spec'].get('containers',[]) if c.get('name')=='worker']
   self.assertEqual(len(workers),1);self.assertEqual(workers[0]['image'],image)
  with tempfile.TemporaryDirectory() as d:
   # One invocation: inspect and render exactly that resulting artifact.
   subprocess.run(['helm','package',str(ROOT),'--version','0.1.1-fixture.1','--destination',d],check=True,stdout=subprocess.PIPE,text=True)
   charts=list(pathlib.Path(d).glob('*.tgz'));self.assertEqual(len(charts),1)
   sha=hashlib.sha256(charts[0].read_bytes()).hexdigest();self.assertEqual(len(sha),64)
   chartmeta=yaml.safe_load(subprocess.check_output(['helm','show','chart',str(charts[0])],text=True));self.assertEqual(chartmeta['version'],'0.1.1-fixture.1')
   packaged_runtime,_=self.render(charts[0],'runtime-only',b);self.assertEqual(packaged_runtime,rb)
   _,objs=self.render(charts[0],'postgresql-pilot',b)
   workers=[c for obj in objs if obj.get('kind')=='Deployment' for c in obj['spec']['template']['spec'].get('containers',[]) if c.get('name')=='worker']
   self.assertEqual(len(workers),1);self.assertEqual(workers[0]['image'],b)

if __name__=='__main__':unittest.main()
