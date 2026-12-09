#!/usr/bin/env python3
"""Offline CI entrypoint: check vendored dependencies and both rendered profiles."""
import hashlib
import pathlib
import subprocess
import sys
import yaml
import gate

ROOT = pathlib.Path(__file__).resolve().parents[1]
FILES = {'vendor/split_worker_gate.py', 'charts/cluster-worker-0.1.1-dbaas.1.tgz',
         'charts/dbaas-control-plane-0.1.1.tgz', 'charts/kubeblocks-1.0.3-dbaas.1.tgz',
         'charts/postgresql-1.0.2.tgz'}


def verify_dependencies(root):
    actual = {str(path.relative_to(root)) for path in (root/'charts').iterdir()}
    wanted = {name for name in FILES if name.startswith('charts/')}
    if actual != wanted:
        raise ValueError('unexpected or missing vendored chart')
    expected = {}
    for line in (root/'dependencies.sha256').read_text(encoding='utf-8').splitlines():
        digest, name = line.split('  ', 1)
        if name in expected or name not in FILES or len(digest) != 64:
            raise ValueError('invalid dependency inventory')
        expected[name] = digest
    if set(expected) != FILES:
        raise ValueError('missing dependency pin')
    for name, digest in expected.items():
        if hashlib.sha256((root/name).read_bytes()).hexdigest() != digest:
            raise ValueError('dependency checksum mismatch: '+name)
    chart = yaml.safe_load((root/'Chart.yaml').read_text(encoding='utf-8'))
    lock = yaml.safe_load((root/'Chart.lock').read_text(encoding='utf-8'))
    declared = {(d['name'], d['version'], d.get('repository', '')) for d in chart['dependencies']}
    locked = {(d['name'], d['version'], d.get('repository', '')) for d in lock['dependencies']}
    if len(declared) != 4 or declared != locked:
        raise ValueError('Chart.yaml and Chart.lock dependency pins differ')


def main():
    try:
        verify_dependencies(ROOT)
        pins = yaml.safe_load((ROOT/'fixtures/image-pins.yaml').read_text(encoding='utf-8'))
        for profile in ('runtime-only', 'postgresql-pilot'):
            proc = subprocess.run(['helm', 'template', 'platform', str(ROOT), '-n', 'dbaas-system',
                                   '-f', str(ROOT/'fixtures'/f'{profile}.yaml')],
                                  check=True, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            objects = [x for x in yaml.safe_load_all(proc.stdout) if x is not None]
            counts, image_count = gate.check_objects(objects, profile, pins[profile], 'dbaas-system')
            print(f'{profile}: resources={counts[0]} api={counts[1]} workers={counts[2]} unique_image_pins={image_count} PASS')
    except (OSError, ValueError, KeyError, yaml.YAMLError, subprocess.CalledProcessError) as error:
        print(f'render validation failed: {error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__': sys.exit(main())
