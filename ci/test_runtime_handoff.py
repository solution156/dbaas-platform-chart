"""Runtime-only install/upgrade integration checks; image refs are fixtures."""
import pathlib
import subprocess
import tempfile
import unittest
import os
import yaml
import candidate
import gate

ROOT=pathlib.Path(__file__).resolve().parents[1]


def template(flags, upgrade):
    cmd=['helm','template','platform',str(ROOT),'-n','dbaas-system',*flags]
    if upgrade:cmd.append('--is-upgrade')
    proc=subprocess.run(cmd,text=True,capture_output=True,check=True)
    return [o for o in yaml.safe_load_all(proc.stdout) if o]


class RuntimeHandoff(unittest.TestCase):
    def test_install_and_upgrade_both_value_paths(self):
        fixture=yaml.safe_load((ROOT/'fixtures/runtime-only.yaml').read_text())
        inventory=yaml.safe_load((ROOT/'fixtures/image-pins.yaml').read_text())['runtime-only']
        expected=set(inventory)
        overlay={'kubeblocks':{'image':fixture['kubeblocks']['image']},
                 'postgresql':{key:fixture['postgresql'][key] for key in ('image','metrics','pgbouncer','versions')}}
        with tempfile.TemporaryDirectory(dir=os.environ.get('TMPDIR')) as tmp:
            path=pathlib.Path(tmp)/'synthetic-pins.yaml';path.write_text(yaml.safe_dump(overlay),encoding='utf-8')
            profiles=[['-f',str(ROOT/'fixtures/runtime-only.yaml')],
                      ['-f',str(ROOT/'install/runtime-only.yaml'),'-f',str(path)]]
            for flags in profiles:
                for upgrade in (False,True):
                    with self.subTest(values=flags[1],upgrade=upgrade):
                        objs=template(flags,upgrade)
                        candidate.check_no_embedded_secrets(objs)
                        counts,number=gate.check_objects(objs,'runtime-only',inventory,'dbaas-system')
                        self.assertEqual((counts[1],counts[2],number),(0,0,7))
                        ids={(o['kind'],o['metadata']['name']) for o in objs}
                        for obj in [('Deployment','platform-kubeblocks'),('ClusterDefinition','postgresql'),('ComponentDefinition','postgresql-17-1.0.2'),('ComponentVersion','postgresql')]:self.assertIn(obj,ids)
                        self.assertFalse(any(o['kind']=='Addon' for o in objs))
                        for obj in objs:
                            if obj['kind'] in ('Deployment','Job','CronJob','StatefulSet','DaemonSet'):
                                self.assertNotIn('dataprotection',obj['metadata']['name'].lower())
                            self.assertNotIn(obj['metadata']['name'],('platform-kubeblocks-dataprotection-exec-worker','platform-kubeblocks-dataprotection-exec-worker-role','platform-kubeblocks-backup-editor-role','platform-kubeblocks-backuppolicy-editor-role','platform-kubeblocks-backuppolicytemplate-role','platform-kubeblocks-restore-editor-role'))
                            if obj['kind']=='ClusterRole' and obj.get('rules'):
                                exclusively_dp=all(set(rule.get('apiGroups',[]))=={'dataprotection.kubeblocks.io'} for rule in obj['rules'])
                                self.assertFalse(exclusively_dp, obj['metadata']['name'])
                        manager=next(o for o in objs if o['kind']=='Deployment' and o['metadata']['name']=='platform-kubeblocks')
                        c=next(c for c in manager['spec']['template']['spec']['containers'] if c['name']=='manager')
                        self.assertIn('--extensions=false',c.get('args',[]))
                        images=set()
                        for obj in objs:gate.collect_images(obj,images)
                        self.assertEqual(images,expected)
                        self.assertFalse(any('/dataprotection' in i or '/datasafed' in i for i in images))
                        if upgrade:self.assertIn(('Job','platform-upgrade-hook-job'),ids)

if __name__=='__main__':unittest.main(verbosity=2)
