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
    # Previously untracked payloads and new active releases must remain restorable.
    candidates=set()
    if (HOME/'manifest.json').exists():
        candidates.update(r['path'] for r in entries() if (ROOT/r['path']).exists())
    pointer=ROOT/'03_预测与展示/运行结果/active.json'
    if pointer.exists():
        data=ROOT/json.loads(pointer.read_text(encoding='utf-8'))['data_directory'].replace('\\','/')
        candidates.update(str(p.relative_to(ROOT)).replace('\\','/') for p in data.iterdir()
                          if p.is_file() and p.stat().st_size>45*1024*1024)
        release=json.loads((data.parent/'manifest.json').read_text(encoding='utf-8'))
        if release.get('fingerprint_schema')=='normalized-text-v2':
            semantic=ROOT/release['topic_directory']/'experiments/semantic_document'
            for name in ['units.jsonl','features.npy']:
                candidates.add(str((semantic/name).relative_to(ROOT)).replace('\\','/'))
    for name in ['sanction_articles.jsonl','sanction_event_article.jsonl','sanction_events.jsonl']:
        candidates.add('01_数据准备/上游语料/数据/'+name)
    topic_roots=[ROOT/'02_文本分析/分析结果/主题分析_全量']
    if pointer.exists():topic_roots.append(ROOT/release['topic_directory'])
    for topic in topic_roots:
        candidates.update(str(p.relative_to(ROOT)).replace('\\','/') for p in topic.rglob('*.jsonl'))
        candidates.update(str(p.relative_to(ROOT)).replace('\\','/') for p in topic.glob('experiments/*/features.npy'))
    raw=subprocess.check_output(['git','ls-tree','-r','-l','-z','HEAD'],cwd=ROOT)
    for entry in raw.split(b'\0'):
        if not entry:continue
        meta,name=entry.split(b'\t',1);size=meta.split()[-1]
        if not size.isdigit() or int(size)<=45*1024*1024:continue
        candidates.add(name.decode('utf-8'))
    for relative in sorted(candidates):
        source=(ROOT/relative).resolve()
        if not source.is_relative_to(ROOT):raise ValueError('Unsafe package path')
        checksum=sha(source);archive=HOME/(checksum[:20]+'.zip')
        record={'path':relative,'bytes':source.stat().st_size,'sha256':checksum}
        if archive.exists() or source.stat().st_size<=40*1024*1024:
            if not archive.exists():
                with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as z:z.write(source,'payload')
            if archive.stat().st_size>45*1024*1024:raise ValueError('Oversized archive: '+relative)
            with zipfile.ZipFile(archive) as z,z.open('payload') as stream:
                h=hashlib.sha256()
                for block in iter(lambda:stream.read(1024*1024),b''):h.update(block)
                if h.hexdigest()!=checksum:raise ValueError('Archive content mismatch')
            record.update(archive=archive.name,archive_sha256=sha(archive))
        else:
            parts=[]
            with source.open('rb') as stream:
                while chunk:=stream.read(40*1024*1024):
                    part_sha=hashlib.sha256(chunk).hexdigest();part=HOME/(part_sha[:20]+'.zip')
                    if not part.exists():
                        with zipfile.ZipFile(part,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as z:z.writestr('payload',chunk)
                    with zipfile.ZipFile(part) as z,z.open('payload') as payload:
                        h=hashlib.sha256()
                        for block in iter(lambda:payload.read(1024*1024),b''):h.update(block)
                        if h.hexdigest()!=part_sha:raise ValueError('Archive part content mismatch')
                    if part.stat().st_size>45*1024*1024:raise ValueError('Oversized archive part')
                    parts.append({'archive':part.name,'archive_sha256':sha(part),'sha256':part_sha,'bytes':len(chunk)})
            record['parts']=parts
        records.append(record)
    if not records:raise ValueError('No large tracked files found')
    (HOME/'manifest.json').write_text(json.dumps({'files':records},ensure_ascii=False,indent=2),encoding='utf-8')
    print('Verified compressed copies for',len(records),'large files; original files unchanged.')


def entries():return json.loads((HOME/'manifest.json').read_text(encoding='utf-8'))['files']


def restore():
    from .restoration import restore as complete_restore
    return complete_restore(ROOT)


def untrack():
    restore()
    subprocess.run(['git','rm','--cached','--ignore-unmatch','--']+[r['path'] for r in entries()],cwd=ROOT,check=True)
    print('Removed large originals from index only; local files preserved.')
