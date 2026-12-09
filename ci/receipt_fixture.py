#!/usr/bin/env python3
"""FIXTURE ONLY: signed-receipt and single-filesystem concurrency experiment.

No GitLab trigger, registry or OCI signature verification is implemented here.
An approved trust policy, cosign verification, Harbor read-back, trusted scan
provenance and distributed serialization are mandatory before deployment.
This module is not invoked by the platform pipeline.
"""
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import tempfile
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

spec=importlib.util.spec_from_file_location('receipt_shape',Path(__file__).with_name('receipt_shape.py'))
shape=importlib.util.module_from_spec(spec)
spec.loader.exec_module(shape)


def _unique(pairs):
    out={}
    for k,v in pairs:
        if k in out: raise ValueError('duplicate JSON key')
        out[k]=v
    return out


def _hash(data): return hashlib.sha256(data).hexdigest()


def apply(receipt_path, signature_path, public_path, chart_path, evidence_dir, state_path, policy):
    """Fixture: verify signed bytes and atomically update one local JSON state."""
    try:
        raw=Path(receipt_path).read_bytes(); signature=Path(signature_path).read_bytes()
        if len(raw)>65536 or len(signature)>1024: raise ValueError('oversized receipt or signature')
        key=serialization.load_pem_public_key(Path(public_path).read_bytes())
        if not isinstance(key,ec.EllipticCurvePublicKey) or not isinstance(key.curve,ec.SECP256R1): raise ValueError('invalid fixture key')
        key.verify(signature,raw,ec.ECDSA(hashes.SHA256()))
        receipt=json.loads(raw,object_pairs_hook=_unique)
        shape.validate(receipt,policy)
        if _hash(Path(chart_path).read_bytes())!=receipt['chart']['sha256']: raise ValueError('leaf checksum mismatch')
        for name in ('scan','smoke','signature'):
            if _hash((Path(evidence_dir)/(name+'.bin')).read_bytes())!=receipt['evidence'][name+'_sha256']:
                raise ValueError('evidence checksum mismatch')
    except (OSError,InvalidSignature,TypeError,KeyError,json.JSONDecodeError) as e:
        raise ValueError('invalid signed fixture receipt') from e
    state_path=Path(state_path);lock_path=state_path.with_name(state_path.name+'.lock')
    with lock_path.open('a+b') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        try:
            state=json.loads(state_path.read_bytes(),object_pairs_hook=_unique)
            if type(state) is not dict or set(state)!={'components','accepted','versions'} or not isinstance(state['components'],dict) or not isinstance(state['accepted'],list) or not isinstance(state['versions'],dict):
                raise ValueError('invalid state')
            rid=_hash(raw)
            if rid in state['accepted']: return 'noop'
            old=state['components'].get('cluster-worker')
            if old and tuple(map(int,receipt['release_tag'][1:].split('.')))<=tuple(map(int,old['release_tag'][1:].split('.'))):
                raise ValueError('old or duplicate release')
            version=receipt['chart']['version'];checksum=receipt['chart']['sha256']
            if version in state['versions'] and state['versions'][version]!=checksum: raise ValueError('leaf version changed bytes')
            state['versions'][version]=checksum
            state['components']['cluster-worker']={'release_tag':receipt['release_tag'],'image':receipt['image'],'chart':receipt['chart'],'source_sha':receipt['source_sha'],'pipeline_id':receipt['pipeline_id']}
            state['accepted'].append(rid)
            encoded=(json.dumps(state,sort_keys=True,indent=2)+'\n').encode()
            fd,tmp=tempfile.mkstemp(prefix='.receipt-',dir=state_path.parent)
            try:
                with os.fdopen(fd,'wb') as f: f.write(encoded);f.flush();os.fsync(f.fileno())
                os.replace(tmp,state_path)
            finally:
                if os.path.exists(tmp):os.unlink(tmp)
            return 'updated'
        finally:
            fcntl.flock(lock,fcntl.LOCK_UN)
