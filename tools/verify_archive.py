#!/usr/bin/env python3
"""Verify file integrity and detect unexpected files in this release."""
import hashlib, sys
from pathlib import Path
root=Path(__file__).resolve().parents[1]
expected={};errors=[]
for line in (root/'SHA256SUMS.txt').read_text(encoding='utf-8').splitlines():
    digest,name=line.split('  ',1);expected[name]=digest
    p=(root/name).resolve()
    if not p.is_relative_to(root) or not p.is_file(): errors.append('Missing or unsafe: '+name)
    elif hashlib.sha256(p.read_bytes()).hexdigest()!=digest: errors.append('Modified: '+name)
for p in root.rglob('*'):
    if not p.is_file(): continue
    n=p.relative_to(root).as_posix()
    if '__pycache__' in p.parts or n.startswith('workspace/') or n=='.repo_studio_paths.json': continue
    if n not in expected and n!='SHA256SUMS.txt': errors.append('Unexpected: '+n)
for message in errors: print(message)
print(str(len(expected))+' files checked; '+str(len(errors))+' errors.')
sys.exit(bool(errors))
