"""Safely restore the complete course package and verify every archived file."""
import argparse
import hashlib
import json
from pathlib import Path
import zipfile

def restore(archive,destination):
    destination=Path(destination).resolve();destination.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(archive) as z:
        manifest=json.loads(z.read('PACKAGE_MANIFEST.json'))
        for name,expected in manifest['files'].items():
            target=(destination/name).resolve()
            if not target.is_relative_to(destination):raise ValueError('Archive path escapes destination')
            content=z.read(name)
            if hashlib.sha256(content).hexdigest()!=expected:raise ValueError('Archive checksum mismatch: '+name)
            if target.exists() and target.read_bytes()!=content:raise ValueError('Existing file differs; choose a fresh destination: '+name)
        for name in list(manifest['files'])+['PACKAGE_MANIFEST.json','verify_package.py']:
            target=(destination/name).resolve()
            if not target.is_relative_to(destination):raise ValueError('Unsafe archive path')
            target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(z.read(name))
    print('Restored and verified',len(manifest['files']),'files to',destination)
    return destination

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('archive');p.add_argument('--output',default='课程大作业恢复');a=p.parse_args();restore(a.archive,a.output)
