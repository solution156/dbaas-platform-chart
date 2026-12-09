import hashlib, importlib.util, json, multiprocessing, pathlib, tempfile, unittest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

ROOT=pathlib.Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('receipt_fixture',ROOT/'ci/receipt_fixture.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

def run_one(args,queue):
 try: queue.put(m.apply(*args))
 except ValueError as e:queue.put('rejected:'+str(e))

class SignedReceiptTests(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.p=pathlib.Path(self.temp.name)
  self.key=ec.generate_private_key(ec.SECP256R1());self.pub=self.p/'public.pem';self.pub.write_bytes(self.key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
  self.state=self.p/'state.json';self.state.write_text(json.dumps({'components':{'operator':{'image':'unchanged'},'postgresql':{'image':'unchanged'}},'accepted':[],'versions':{}}))
  self.policy={'source_project':'example/worker','image_repository':'registry.invalid/example/cluster-worker'}
 def make(self,version):
  folder=self.p/version;folder.mkdir();chart=folder/'leaf.tgz';chart.write_bytes(('leaf-'+version).encode())
  evidence={}
  for name in ('scan','smoke','signature'):
   b=(name+'-'+version).encode();(folder/(name+'.bin')).write_bytes(b);evidence[name+'_sha256']=hashlib.sha256(b).hexdigest()
  d='sha256:'+hashlib.sha256(('image-'+version).encode()).hexdigest()
  r={'schema':1,'component':'cluster-worker','source_project':'example/worker','source_sha':'b'*40,'release_tag':'v'+version,'pipeline_id':int(version.split('.')[-1])+1,'image':'registry.invalid/example/cluster-worker@'+d,'scan_digest':d,'smoke_digest':d,'signature_digest':d,'evidence':evidence,'chart':{'version':version,'sha256':hashlib.sha256(chart.read_bytes()).hexdigest()},'inventory':['cluster-worker']}
  raw=json.dumps(r,sort_keys=True,separators=(',',':')).encode();receipt=folder/'receipt.json';receipt.write_bytes(raw);signature=folder/'signature.der';signature.write_bytes(self.key.sign(raw,ec.ECDSA(hashes.SHA256())))
  return (receipt,signature,self.pub,chart,folder,self.state,self.policy)
 def test_signed_accept_and_replay_noop(self):
  a=self.make('1.0.0');self.assertEqual(m.apply(*a),'updated');before=self.state.read_bytes();self.assertEqual(m.apply(*a),'noop');self.assertEqual(before,self.state.read_bytes())
 def test_bad_signature_evidence_and_older_release(self):
  newer=self.make('1.0.2');m.apply(*newer)
  old=self.make('1.0.1')
  with self.assertRaises(ValueError):m.apply(*old)
  self.assertEqual(json.loads(self.state.read_text())['components']['cluster-worker']['release_tag'],'v1.0.2')
  old[1].write_bytes(b'invalid')
  with self.assertRaises(ValueError):m.apply(*old)
  newer[4].joinpath('scan.bin').write_bytes(b'changed')
  with self.assertRaises(ValueError):m.apply(*newer)
 def test_mismatched_digest_and_unknown_source_rejected_even_if_signed(self):
  a=self.make('1.0.0')
  for field,value in [('smoke_digest','sha256:'+'f'*64),('source_project','unknown/worker')]:
   r=json.loads(a[0].read_text());original=r[field];r[field]=value
   raw=json.dumps(r,sort_keys=True,separators=(',',':')).encode();a[0].write_bytes(raw);a[1].write_bytes(self.key.sign(raw,ec.ECDSA(hashes.SHA256())))
   with self.assertRaises(ValueError):m.apply(*a)
   r[field]=original;raw=json.dumps(r,sort_keys=True,separators=(',',':')).encode();a[0].write_bytes(raw);a[1].write_bytes(self.key.sign(raw,ec.ECDSA(hashes.SHA256())))
 def test_same_leaf_version_with_other_bytes_rejected(self):
  first=self.make('1.0.0');m.apply(*first)
  first[3].write_bytes(b'different valid chart bytes')
  r=json.loads(first[0].read_text());r['release_tag']='v1.0.1';r['pipeline_id']=9;r['chart']['sha256']=hashlib.sha256(first[3].read_bytes()).hexdigest()
  raw=json.dumps(r,sort_keys=True,separators=(',',':')).encode();first[0].write_bytes(raw);first[1].write_bytes(self.key.sign(raw,ec.ECDSA(hashes.SHA256())))
  with self.assertRaises(ValueError):m.apply(*first)
 def test_concurrent_worker_releases_preserve_other_pins(self):
  a=self.make('1.0.1');b=self.make('1.0.2');queue=multiprocessing.Queue();ps=[multiprocessing.Process(target=run_one,args=(x,queue)) for x in (a,b)]
  for p in ps:p.start()
  for p in ps:p.join(15);self.assertEqual(p.exitcode,0)
  outcomes=[queue.get(timeout=2) for _ in ps];self.assertIn('updated',outcomes)
  state=json.loads(self.state.read_text());self.assertEqual(state['components']['cluster-worker']['release_tag'],'v1.0.2');self.assertEqual(state['components']['operator'],{'image':'unchanged'});self.assertEqual(state['components']['postgresql'],{'image':'unchanged'})

if __name__=='__main__':unittest.main()
