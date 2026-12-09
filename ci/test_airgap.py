import hashlib
import pathlib
import subprocess
import unittest
import yaml
import gate
import candidate


def addon(image, url):
    return {'apiVersion':'extensions.kubeblocks.io/v1alpha1','kind':'Addon','metadata':{'name':'unexpected'},'spec':{'helm':{'chartsImage':image,'chartLocationURL':url},'installable':{'autoInstall':True}}}

class AirgapTests(unittest.TestCase):
    def test_addon_charts_image_outside_bom_mirror_rejected(self):
        obj=addon('external.example/evil@sha256:'+'a'*64,'https://mirror.example/charts/postgresql.tgz')
        with self.assertRaisesRegex(ValueError,'chartsImage'):
            gate.validate_addon_sources([obj],{'mirror.example/ok@sha256:'+'a'*64},{'https://mirror.example/charts/postgresql.tgz'},{'mirror.example'})

    def test_addon_chart_location_outside_bom_mirror_rejected(self):
        image='mirror.example/ok@sha256:'+'a'*64
        obj=addon(image,'https://evil.example/charts/postgresql.tgz')
        with self.assertRaisesRegex(ValueError,'chartLocationURL'):
            gate.validate_addon_sources([obj],{image},{'https://mirror.example/charts/postgresql.tgz'},{'mirror.example'})

    def test_invalid_registry_rejected_even_if_listed(self):
        bom={'schema':1,'profile':'runtime-only','mirror_registries':['registry.invalid'],
             'images':['registry.invalid/example/db@sha256:'+hashlib.sha256(b'not-approved').hexdigest()],'addon_chart_urls':[]}
        raw=yaml.safe_dump(bom).encode()
        with self.assertRaisesRegex(ValueError,'registry'): candidate.validate_bom(bom,raw,hashlib.sha256(raw).hexdigest())

    def test_obvious_synthetic_digest_rejected(self):
        bom={'schema':1,'profile':'runtime-only','mirror_registries':['mirror.company.internal'],
             'images':['mirror.company.internal/db@sha256:'+'a'*64],'addon_chart_urls':[]}
        raw=yaml.safe_dump(bom).encode()
        with self.assertRaisesRegex(ValueError,'synthetic'): candidate.validate_bom(bom,raw,hashlib.sha256(raw).hexdigest())

    def test_addon_external_sources_rejected_by_full_gate(self):
        root=pathlib.Path(__file__).resolve().parents[1]
        p=subprocess.run(['helm','template','platform',str(root),'-n','dbaas-system','-f',str(root/'fixtures/runtime-only.yaml')],capture_output=True,text=True,check=True)
        objects=[o for o in yaml.safe_load_all(p.stdout) if o]
        pins=yaml.safe_load((root/'fixtures/image-pins.yaml').read_text())['runtime-only']
        img='mirror.example/charts@sha256:'+'a'*64;url='https://mirror.example/postgresql.tgz'
        for injected,message in [(addon('evil.example/charts@sha256:'+'b'*64,url),'chartsImage'),(addon(img,'https://evil.example/chart.tgz'),'chartLocationURL')]:
            with self.subTest(field=message), self.assertRaisesRegex(ValueError,message):
                gate.check_objects(objects+[injected],'runtime-only',pins+[img],'dbaas-system',{'registry.invalid','mirror.example'},[url])

    def test_no_addon_cr_even_if_mirror_inventory_approved(self):
        root=pathlib.Path(__file__).resolve().parents[1]
        p=subprocess.run(['helm','template','platform',str(root),'-n','dbaas-system','-f',str(root/'fixtures/runtime-only.yaml')],capture_output=True,text=True,check=True)
        objects=[o for o in yaml.safe_load_all(p.stdout) if o]
        pins=yaml.safe_load((root/'fixtures/image-pins.yaml').read_text())['runtime-only']
        image='mirror.example/charts@sha256:'+'a'*64;url='https://mirror.example/postgresql.tgz'
        objects.append(addon(image,url))
        with self.assertRaisesRegex(ValueError,'sole addon owner'):
            gate.check_objects(objects,'runtime-only',pins+[image],'dbaas-system',{'mirror.example','registry.invalid'},[url])

    def test_inline_secret_and_list_rejected(self):
        with self.assertRaisesRegex(ValueError,'inline data'):
            candidate.check_no_embedded_secrets([{'kind':'Secret','stringData':{'key':'fixture-only'}}])
        with self.assertRaisesRegex(ValueError,'List resources'):
            gate.check_objects([{'kind':'List','items':[]}],'runtime-only',[],'dbaas-system')

    def test_autoinstall_helm_override_rejected(self):
        root=pathlib.Path(__file__).resolve().parents[1]
        p=subprocess.run(['helm','template','platform',str(root),'-n','dbaas-system','-f',str(root/'fixtures/runtime-only.yaml'),'--set','kubeblocks.autoInstalledAddons[0]=postgresql'],capture_output=True,text=True)
        self.assertNotEqual(p.returncode,0)

    def test_missing_or_mismatched_external_approval_rejected(self):
        bom={'schema':1,'profile':'runtime-only','mirror_registries':['mirror.example'],
             'images':['mirror.example/db@sha256:'+'0123456789abcdef'*4],'addon_chart_urls':[]}
        raw=yaml.safe_dump(bom).encode()
        for digest in ('','0'*64):
            with self.subTest(digest=digest), self.assertRaisesRegex(ValueError, 'BOM SHA-256'):
                candidate.validate_bom(bom,raw,digest)

if __name__=='__main__': unittest.main(verbosity=2)
