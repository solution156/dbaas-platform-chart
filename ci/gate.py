"""Fail-closed checks for rendered local umbrella profiles."""
import importlib.util
import os
import pathlib
import re
import tempfile
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location('split_worker_gate', ROOT/'vendor/split_worker_gate.py')
assert _spec is not None and _spec.loader is not None
split = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(split)
IMAGE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._:/-]*(?::[A-Za-z0-9._-]+)?@sha256:[a-f0-9]{64}$')


def validate_addon_sources(objects, allowed_images, allowed_urls, mirror_registries):
    from urllib.parse import urlsplit
    for obj in objects:
        if obj.get('kind') != 'Addon':
            continue
        helm = (obj.get('spec') or {}).get('helm') or {}
        image, url = helm.get('chartsImage'), helm.get('chartLocationURL')
        if image and (image not in allowed_images or image.split('/', 1)[0] not in mirror_registries or not IMAGE.fullmatch(image)):
            raise ValueError('Addon chartsImage outside pinned inventory/mirror')
        if not isinstance(url, str) or url not in allowed_urls:
            raise ValueError('Addon chartLocationURL outside inventory/mirror')
        parsed = urlsplit(url)
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError('Addon chartLocationURL contains unsupported URL fields')
        if parsed.scheme == 'file':
            if not image or parsed.netloc or not parsed.path.startswith('/') or '..' in parsed.path.split('/'):
                raise ValueError('Addon chartLocationURL file path lacks a pinned chart image')
        elif parsed.scheme not in ('https', 'oci') or parsed.netloc not in mirror_registries:
            raise ValueError('Addon chartLocationURL outside mirror')


def collect_images(obj, found):
    if isinstance(obj, dict):
        if isinstance(obj.get('name'), str) and obj['name'].endswith('_IMAGE') and isinstance(obj.get('value'), str):
            found.add(obj['value'])
        for key, value in obj.items():
            if key == 'image' and isinstance(value, str):
                found.add(value)
            if key == 'images' and isinstance(value, dict):
                for image in value.values():
                    if not isinstance(image, str):
                        raise ValueError('non-string ComponentVersion image')
                    found.add(image)
            collect_images(value, found)
    elif isinstance(obj, list):
        for value in obj:
            collect_images(value, found)


def check_objects(objects, profile, expected_images, release_namespace, mirror_registries=None, addon_urls=()):
    if any(str(x.get('kind', '')).endswith('List') for x in objects):
        raise ValueError('Kubernetes List resources are unsupported by the gate')
    if not isinstance(expected_images, list) or len(expected_images) != len(set(expected_images)):
        raise ValueError('image pin inventory is missing or contains duplicates')
    mirrors = set(mirror_registries) if mirror_registries is not None else {image.split('/', 1)[0] for image in expected_images}
    validate_addon_sources(objects, set(expected_images), set(addon_urls), mirrors)
    if any(x.get('kind') == 'Addon' for x in objects):
        raise ValueError('Addon CR is forbidden: PostgreSQL leaf is sole addon owner')
    required = {('Deployment', 'platform-kubeblocks'), ('ClusterDefinition', 'postgresql'),
                ('ComponentVersion', 'postgresql'), ('ComponentDefinition', 'postgresql-17-1.0.2')}
    identities = {(x.get('kind'), (x.get('metadata') or {}).get('name')) for x in objects}
    missing = required - identities
    if missing:
        raise ValueError('required operator/addon resources absent: ' + str(sorted(missing)))
    with tempfile.TemporaryDirectory(dir=os.environ.get('TMPDIR')) as folder:
        path = pathlib.Path(folder)/'render.yaml'
        path.write_text(yaml.safe_dump_all(objects), encoding='utf-8')
        counts = split.inspect([path], profile, release_namespace)
    images = set()
    for obj in objects:
        collect_images(obj, images)
    if not images or any(not IMAGE.fullmatch(img) for img in images):
        raise ValueError('render includes an image without an immutable sha256 digest')
    if images != set(expected_images):
        raise ValueError('rendered images do not match the profile image pin inventory')
    return counts, len(images)
