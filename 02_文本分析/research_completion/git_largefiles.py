"""Keep large generated files locally and distribute verified compressed copies."""
import hashlib
import json
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
HOME=ROOT/'03_预测与展示/Git大文件包'


def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda:stream.read(1024*1024),b''):h.update(block)
    return h.hexdigest()


def pack():
    HOME.mkdir(parents=True,exist_ok=True);records=[]
    raw=subprocess.check_output(['git','ls-tree','-r','-l','-z','HEAD'],cwd=ROOT)
    for entry in raw.split(b'\0'):
        if not entry:continue
        meta,name=entry.split(b'\t',1);size=meta.split()[-1]
        if not size.isdigit() or int(size)<=45*1024*1024:continue
        relative=name.decode('utf-8');source=ROOT/relative
        checksum=sha(source);archive=HOME/(checksum[:20]+'.zip')
        if not archive.exists():
            with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as z:z.write(source,'payload')
        if archive.stat().st_size>45*1024*1024:raise ValueError('Compressed file requires splitting: '+relative)
        with zipfile.ZipFile(archive) as z:
            with z.open('payload') as stream:
                h=hashlib.sha256()
                for chunk in iter(lambda:stream.read(1024*1024),b''):h.update(chunk)
                if h.hexdigest()!=checksum:raise ValueError('Archive content mismatch')
        records.append({'path':relative,'bytes':source.stat().st_size,'sha256':checksum,
                        'archive':archive.name,'archive_sha256':sha(archive)})
    if not records:raise ValueError('No large tracked files found')
    (HOME/'manifest.json').write_text(json.dumps({'files':records},ensure_ascii=False,indent=2),encoding='utf-8')
    print('Verified compressed copies for',len(records),'large files; original files unchanged.')


def entries():return json.loads((HOME/'manifest.json').read_text(encoding='utf-8'))['files']


def restore():
    for r in entries():
        target=(ROOT/r['path']).resolve()
        if not target.is_relative_to(ROOT):raise ValueError('Unsafe restore path')
        if target.exists():
            if sha(target)!=r['sha256']:raise ValueError('Existing content differs: '+r['path'])
            continue
        archive=HOME/r['archive']
        if sha(archive)!=r['archive_sha256']:raise ValueError('Archive checksum mismatch')
        target.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
            temporary=Path(tmp)/'payload'
            with zipfile.ZipFile(archive) as z,z.open('payload') as source,temporary.open('wb') as out:shutil.copyfileobj(source,out)
            if sha(temporary)!=r['sha256']:raise ValueError('Restored content mismatch')
            temporary.replace(target)
    print('Large-file restore and checksum verification passed.')


def untrack():
    restore()
    subprocess.run(['git','rm','--cached','--ignore-unmatch','--']+[r['path'] for r in entries()],cwd=ROOT,check=True)
    print('Removed large originals from index only; local files preserved.')
