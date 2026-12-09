#!/usr/bin/env python3
"""Candidate gate: exact values + externally approved, independent image BOM."""
import argparse
import hashlib
import hmac
import pathlib
import re
import subprocess
import sys
import yaml
import gate
import validate

ROOT = pathlib.Path(__file__).resolve().parents[1]


def synthetic_digest(value):
    # Detect obvious placeholders; this is NOT proof a remaining digest exists.
    return any(value == value[:n] * (64 // n) for n in (1, 2, 4, 8, 16, 32))


def validate_bom(bom, raw, approved_sha256):
    if not re.fullmatch(r'[a-f0-9]{64}', approved_sha256 or ''):
        raise ValueError('BLOCKED: independent approved BOM SHA-256 is required')
    if not hmac.compare_digest(hashlib.sha256(raw).hexdigest(), approved_sha256):
        raise ValueError('BOM SHA-256 differs from independent approval')
    if not isinstance(bom, dict) or set(bom) != {'schema','profile','mirror_registries','images','addon_chart_urls'} or bom['schema'] != 1:
        raise ValueError('invalid BOM structure')
    if bom['profile'] not in ('runtime-only','postgresql-pilot'):
        raise ValueError('invalid BOM profile')
    mirrors, images, urls = bom['mirror_registries'], bom['images'], bom['addon_chart_urls']
    if not isinstance(mirrors, list) or not mirrors or len(mirrors) != len(set(mirrors)):
        raise ValueError('mirror registry list is missing or duplicated')
    for host in mirrors:
        if not isinstance(host,str) or not re.fullmatch(r'[a-z0-9][a-z0-9.-]*(?::[0-9]{1,5})?',host):
            raise ValueError('invalid mirror registry')
        hostname=host.split(':',1)[0]
        if hostname=='localhost' or hostname.endswith(('.invalid','.test','.example')) or hostname in ('example.com','example.org','example.net'):
            raise ValueError('fixture or reserved registry forbidden')
    if not isinstance(images,list) or not images or len(images)!=len(set(images)):
        raise ValueError('image BOM missing or duplicated')
    for image in images:
        if not isinstance(image,str) or not gate.IMAGE.fullmatch(image) or image.split('/',1)[0] not in mirrors:
            raise ValueError('image BOM includes an unpinned image or a non-mirror registry')
        digest=image.rsplit('@sha256:',1)[1]
        if synthetic_digest(digest):
            raise ValueError('obvious synthetic digest forbidden')
    if not isinstance(urls,list) or len(urls)!=len(set(urls)) or not all(isinstance(x,str) for x in urls):
        raise ValueError('addon chart URL inventory invalid')
    return bom


def check_no_embedded_secrets(objects):
    for obj in objects:
        if obj.get('kind') == 'Secret' and (obj.get('data') or obj.get('stringData')):
            raise ValueError('BLOCKED: rendered Secret contains inline data; use an externally managed Secret reference')


def validate_values(values, profile):
    if not isinstance(values,dict): raise ValueError('candidate values must be a YAML object')
    kb=values.get('kubeblocks') or {}
    if kb.get('autoInstalledAddons') != []:
        raise ValueError('candidate must explicitly disable operator autoInstalledAddons')
    image=kb.get('image') or {}
    if not image.get('operatorRef') or not (image.get('tools') or {}).get('ref'):
        raise ValueError('BLOCKED: independent operatorRef and tools.ref pins required')
    if profile == 'runtime-only' and ((values.get('features') or {}).get('api') or (values.get('features') or {}).get('worker')):
        raise ValueError('runtime-only cannot enable API or worker')


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--values',required=True,help='exact single values file for install')
    parser.add_argument('--bom',required=True,help='independent BOM file')
    parser.add_argument('--approved-bom-sha256',required=True,help='hash independently approved out of band')
    parser.add_argument('--profile',choices=['runtime-only','postgresql-pilot'],required=True)
    args=parser.parse_args(argv)
    try:
        if not args.values or not args.bom: raise ValueError('BLOCKED: exact candidate values and independently approved BOM required')
        values_path=pathlib.Path(args.values).resolve();bom_path=pathlib.Path(args.bom).resolve()
        if values_path == bom_path or (ROOT/'fixtures') in values_path.parents or (ROOT/'fixtures') in bom_path.parents:
            raise ValueError('fixture or same values/BOM file forbidden for candidate')
        raw=bom_path.read_bytes();bom=validate_bom(yaml.safe_load(raw),raw,args.approved_bom_sha256)
        if bom['profile']!=args.profile: raise ValueError('BOM profile mismatch')
        values_raw=values_path.read_bytes()
        values= yaml.safe_load(values_raw);validate_values(values,args.profile)
        validate.verify_dependencies(ROOT)
        for upgrade in (False, True):
            if values_path.read_bytes() != values_raw: raise ValueError('candidate values changed during validation')
            cmd=['helm','template','platform',str(ROOT),'-n','dbaas-system','-f',str(values_path)]
            if upgrade:cmd.append('--is-upgrade')
            p=subprocess.run(cmd,check=True,capture_output=True,text=True)
            objects=[o for o in yaml.safe_load_all(p.stdout) if o is not None]
            check_no_embedded_secrets(objects)
            result,count=gate.check_objects(objects,args.profile,bom['images'],'dbaas-system',bom['mirror_registries'],bom['addon_chart_urls'])
            if values_path.read_bytes() != values_raw: raise ValueError('candidate values changed during validation')
            print(('upgrade' if upgrade else 'install')+f': resources={result[0]} api={result[1]} workers={result[2]} image_pins={count} PASS')
        print('values_sha256='+hashlib.sha256(values_raw).hexdigest()+' bom_sha256='+hashlib.sha256(raw).hexdigest())
        return 0
    except (OSError,ValueError,KeyError,TypeError,yaml.YAMLError,subprocess.CalledProcessError) as err:
        print('candidate rejected: '+str(err),file=sys.stderr)
        return 1


if __name__=='__main__':sys.exit(main())
