#!/usr/bin/env python3
"""Package once *after* candidate validation; artifact is not a release approval."""
import argparse, hashlib, os, pathlib, subprocess, sys, tempfile
ROOT=pathlib.Path(__file__).resolve().parents[1]
def sha(data): return hashlib.sha256(data).hexdigest()
def main():
 p=argparse.ArgumentParser(description=__doc__)
 p.add_argument('--profile',choices=('runtime-only','postgresql-pilot'),default='runtime-only')
 p.add_argument('--values',required=True);p.add_argument('--bom',required=True)
 p.add_argument('--approved-bom-sha256',required=True);p.add_argument('--output',required=True)
 a=p.parse_args();values=pathlib.Path(a.values).resolve();bom=pathlib.Path(a.bom).resolve();out=pathlib.Path(a.output).resolve()
 try:
  if out.exists():raise ValueError('output already exists; refusing overwrite')
  before_values=values.read_bytes();before_bom=bom.read_bytes()
  cmd=[sys.executable,str(ROOT/'ci/candidate.py'),'--profile',a.profile,'--values',str(values),'--bom',str(bom),'--approved-bom-sha256',a.approved_bom_sha256]
  subprocess.run(cmd,check=True)
  with tempfile.TemporaryDirectory(dir=os.environ.get('TMPDIR')) as temp:
   subprocess.run(['helm','package',str(ROOT),'--destination',temp],check=True)
   archives=list(pathlib.Path(temp).glob('*.tgz'))
   if len(archives)!=1:raise ValueError('expected exactly one chart archive')
   archive=archives[0]
   for upgrade in (False,True):
    if values.read_bytes()!=before_values or bom.read_bytes()!=before_bom:raise ValueError('candidate input changed')
    args=['-n','dbaas-system','-f',str(values)]+(['--is-upgrade'] if upgrade else [])
    source=subprocess.check_output(['helm','template','platform',str(ROOT),*args])
    packaged=subprocess.check_output(['helm','template','platform',str(archive),*args])
    if source!=packaged:raise ValueError('source and packaged render differ')
   if values.read_bytes()!=before_values or bom.read_bytes()!=before_bom:raise ValueError('candidate input changed')
   digest=sha(archive.read_bytes())
   out.mkdir(parents=True,exist_ok=False)
   target=out/archive.name
   with target.open('xb') as f: f.write(archive.read_bytes())
   (out/'SHA256SUMS').write_text(digest+'  '+target.name+'\n')
   (out/'NOT-PROMOTABLE.txt').write_text('LOCAL/CI PACKAGE ONLY: no source provenance, OCI signature, Harbor read-back or approval established by this job.\n')
   print('chart_sha256='+digest+' values_sha256='+sha(before_values)+' bom_sha256='+sha(before_bom))
  return 0
 except (OSError,ValueError,subprocess.CalledProcessError) as e:
  print('package blocked: '+str(e),file=sys.stderr);return 1
if __name__=='__main__':sys.exit(main())
