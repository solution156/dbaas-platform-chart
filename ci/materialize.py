#!/usr/bin/env python3
"""Create an isolated chart with deterministic, checksum-verified leaf archives."""
import argparse, gzip, hashlib, io, json, os, pathlib, shutil, subprocess, sys, tarfile, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
LEAVES = ('cluster-worker', 'dbaas-control-plane', 'kubeblocks', 'postgresql')

def verify_source(source):
    lock = json.loads((source/'leaf-source-lock.json').read_text())
    if lock.get('schema') != 1 or not isinstance(lock.get('files'), dict):
        raise ValueError('invalid leaf source lock')
    actual = {}
    for name in LEAVES:
        for root, dirs, files in os.walk(source/'charts'/name, followlinks=False):
            for item in dirs:
                if (pathlib.Path(root)/item).is_symlink(): raise ValueError('leaf symlinks are forbidden')
            for item in files:
                path = pathlib.Path(root)/item
                if path.is_symlink(): raise ValueError('leaf symlinks are forbidden')
                actual[path.relative_to(source).as_posix()] = {'sha256': hashlib.sha256(path.read_bytes()).hexdigest(), 'executable': bool(path.stat().st_mode & 0o111)}
    if actual != lock['files']: raise ValueError('leaf source checksum mismatch')

def canonicalize(source, destination):
    """Normalize metadata only; preserve Helm-produced chart bytes and file modes."""
    with tarfile.open(source, 'r:gz') as original:
        members = original.getmembers()
        names = [m.name for m in members]
        if len(names) != len(set(names)) or any(not m.isfile() or m.name.startswith('/') or '..' in pathlib.PurePosixPath(m.name).parts for m in members):
            raise ValueError('unsafe or duplicate member in Helm package')
        with destination.open('wb') as raw:
            with gzip.GzipFile(filename='', mode='wb', fileobj=raw, mtime=0) as gz:
                with tarfile.open(fileobj=gz, mode='w', format=tarfile.PAX_FORMAT) as out:
                    for member in sorted(members, key=lambda m: m.name):
                        stream = original.extractfile(member)
                        if stream is None: raise ValueError('unable to read chart member')
                        data = stream.read()
                        info = tarfile.TarInfo(member.name)
                        info.size = len(data); info.mode = member.mode & 0o777
                        info.mtime = 0; info.uid = info.gid = 0
                        info.uname = info.gname = ''
                        out.addfile(info, io.BytesIO(data))

def materialize(source, destination):
    source = pathlib.Path(source).resolve(); destination = pathlib.Path(destination).resolve()
    if destination.exists() or destination.is_relative_to(source) or source.is_relative_to(destination):
        raise ValueError('destination must be a new separate directory')
    charts = source / 'charts'
    if set(p.name for p in charts.iterdir()) != set(LEAVES) or any(not (charts/n).is_dir() or (charts/n).is_symlink() for n in LEAVES):
        raise ValueError('source must contain exactly the four chart directories')
    verify_source(source)
    try:
        shutil.copytree(source, destination, symlinks=True, ignore=shutil.ignore_patterns('.git', '__pycache__', '*.pyc'))
        with tempfile.TemporaryDirectory(dir=os.environ.get('TMPDIR')) as tmp:
            for name in LEAVES:
                leaf = destination / 'charts' / name
                if any(p.is_symlink() for p in leaf.rglob('*')):
                    raise ValueError('leaf symlinks are forbidden')
                subprocess.run(['helm', 'package', str(leaf), '--destination', tmp], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                packages = list(pathlib.Path(tmp).glob(name+'-*.tgz'))
                if len(packages) != 1: raise ValueError('expected one package for '+name)
                canonicalize(packages[0], destination/'charts'/packages[0].name)
                packages[0].unlink(); shutil.rmtree(leaf)
        sys.path.insert(0, str(destination/'ci'))
        import validate
        validate.verify_dependencies(destination)
        return destination
    except BaseException:
        if destination.exists(): shutil.rmtree(destination)
        raise

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output', required=True)
    args = p.parse_args()
    try:
        materialize(ROOT, args.output)
        print('PASS: four materialized leaf archives match pinned checksums')
        return 0
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print('materialization blocked: '+str(error), file=sys.stderr)
        return 1

if __name__ == '__main__': sys.exit(main())
