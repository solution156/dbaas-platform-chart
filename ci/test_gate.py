import copy
import pathlib
import os
import shutil
import tempfile
import validate
import subprocess
import unittest
import yaml
import gate

ROOT = pathlib.Path(__file__).resolve().parents[1]

def render(profile, *extra):
    p = subprocess.run(['helm', 'template', 'platform', str(ROOT), '-n', 'dbaas-system',
                        '-f', str(ROOT/'fixtures'/f'{profile}.yaml'), *extra], capture_output=True, text=True)
    if p.returncode: raise ValueError(p.stderr)
    return [x for x in yaml.safe_load_all(p.stdout) if x]

class GateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pins = yaml.safe_load((ROOT/'fixtures/image-pins.yaml').read_text())
        cls.runtime = render('runtime-only')
        cls.pilot = render('postgresql-pilot')

    def check(self, objs, profile='postgresql-pilot'):
        return gate.check_objects(objs, profile, self.pins[profile], 'dbaas-system')

    def test_valid_profiles(self):
        self.check(self.runtime, 'runtime-only')
        self.check(self.pilot)

    def test_missing_operator_and_addon_rejected(self):
        for remove in [('Deployment','platform-kubeblocks'),('ComponentVersion','postgresql'),('ClusterDefinition','postgresql')]:
            filtered = [o for o in self.pilot if (o['kind'],o['metadata']['name']) != remove]
            with self.subTest(remove=remove), self.assertRaises(ValueError): self.check(filtered)

    def test_unpinned_and_wrong_digest_rejected(self):
        for image in ['registry.invalid/x:latest','registry.invalid/example/worker@sha256:'+'5'*64]:
            objs=copy.deepcopy(self.pilot)
            w=next(o for o in objs if o['kind']=='Deployment' and o['metadata']['name']=='platform-worker')
            w['spec']['template']['spec']['containers'][0]['image']=image
            with self.subTest(image=image), self.assertRaises(ValueError): self.check(objs)

    def test_addon_image_unpinned_rejected(self):
        objs=copy.deepcopy(self.pilot)
        comp=next(o for o in objs if o['kind']=='ComponentVersion' and o['metadata']['name']=='postgresql')
        comp['spec']['releases'][0]['images']['postgresql']='registry.invalid/example/spilo:latest'
        with self.assertRaises(ValueError): self.check(objs)

    def test_two_distinct_workers_rejected(self):
        objs=copy.deepcopy(self.pilot)
        worker=copy.deepcopy(next(o for o in objs if o['kind']=='Deployment' and o['metadata']['name']=='platform-worker'))
        worker['metadata']['name']='second-worker';objs.append(worker)
        with self.assertRaises(ValueError): self.check(objs)

    def test_dependency_tamper_rejected(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get('TMPDIR')) as temp:
            copy_root=pathlib.Path(temp)
            for name in [*validate.FILES, 'dependencies.sha256', 'Chart.yaml', 'Chart.lock']:
                dest=copy_root/name;dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT/name, dest)
            validate.verify_dependencies(copy_root)
            with (copy_root/'charts/postgresql-1.0.2.tgz').open('ab') as out: out.write(b'changed')
            with self.assertRaisesRegex(ValueError, 'checksum mismatch'):
                validate.verify_dependencies(copy_root)

    def test_legacy_writer_and_missing_dependencies_rejected_at_render(self):
        for override in ['controlPlane.worker.enabled=true','controlPlane.worker.enabled=null','controlPlane=null','features.operator=false','features.postgresql=false']:
            with self.subTest(override=override), self.assertRaises(ValueError):
                render('postgresql-pilot','--set',override)

if __name__ == '__main__': unittest.main(verbosity=2)
