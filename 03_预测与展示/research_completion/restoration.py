"""One offline restore plan for the original delivery, supplement and caches.

All archives and existing targets are checked before writing any missing file.
Existing differing files are never overwritten. Only the standard library is used.
"""
import hashlib
import json
import shutil
import tempfile
import zipfile
from pathlib import Path

from topic_analysis.common import ROOT
from .git_largefiles import sha

ORIGINAL_SHA='d872da4f1f9818a3fad200e3f31cc205f63aa968726d5dcc2b593e730e702117'


def inside(root, relative):
    target=(root/relative).resolve()
    if not target.is_relative_to(root.resolve()):raise ValueError('恢复路径越界：'+str(relative))
    return target


def plan(root=ROOT):
    root=Path(root).resolve();records=[];archives={}
    original=root/'02_文本分析/原始抽取'
    archive=original/'NLP交付包_v1_20261105.zip'
    if not archive.is_file() or sha(archive)!=ORIGINAL_SHA:raise ValueError('原始交付压缩包缺失或校验失败：'+str(archive))
    archives[archive]=ORIGINAL_SHA
    with zipfile.ZipFile(archive) as z:
        manifest=json.loads(z.read('NLP交付包/manifest.json'))
        for r in manifest['files']:
            if not r['path'].startswith('data/'):continue
            records.append({'path':str((original/'交付包'/r['path']).relative_to(root)),
                'sha256':r['sha256'],'bytes':r['bytes'],
                'parts':[(archive,'NLP交付包/'+r['path'])]})
    supplement=root/'02_文本分析/全量补标'
    spec=json.loads((supplement/'数据包/manifest.json').read_text(encoding='utf-8-sig'))
    for name,r in spec['archives'].items():archives[inside(supplement/'数据包',name)]=r['sha256']
    for name,r in spec['files'].items():
        target=inside(supplement,name)
        records.append({'path':str(target.relative_to(root)),'sha256':r['sha256'],'bytes':r['bytes'],
            'parts':[(inside(supplement/'数据包',p['archive']),p['member']) for p in r['parts']]})
    home=root/'03_预测与展示/Git大文件包'
    for r in json.loads((home/'manifest.json').read_text(encoding='utf-8-sig'))['files']:
        parts=r.get('parts') or [r]
        for p in parts:archives[inside(home,p['archive'])]=p['archive_sha256']
        records.append({**r,'parts':[(inside(home,p['archive']),'payload') for p in parts]})
    return records,archives


def restore(root=ROOT):
    root=Path(root).resolve();records,archives=plan(root)
    seen={}
    for r in records:
        target=inside(root,r['path'])
        if target in seen and seen[target]!=r['sha256']:raise ValueError('恢复清单相互冲突：'+str(target))
        seen[target]=r['sha256']
        if target.exists() and (not target.is_file() or sha(target)!=r['sha256']):
            raise ValueError('已有文件内容不同，未覆盖：'+str(target))
    for archive,checksum in archives.items():
        if not archive.is_file() or sha(archive)!=checksum:
            raise ValueError('压缩包缺失或校验失败：'+str(archive))
    # Validate member existence before any output is created.
    for r in records:
        for archive,member in r['parts']:
            with zipfile.ZipFile(archive) as z:z.getinfo(member)
    restored=0
    for r in records:
        target=inside(root,r['path'])
        if target.exists():continue
        target.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=target.parent) as directory:
            temporary=Path(directory)/'payload'
            with temporary.open('wb') as output:
                for archive,member in r['parts']:
                    with zipfile.ZipFile(archive) as z,z.open(member) as source:
                        shutil.copyfileobj(source,output,1024*1024)
            if temporary.stat().st_size!=r['bytes'] or sha(temporary)!=r['sha256']:
                raise ValueError('恢复内容校验失败：'+r['path'])
            # Recheck before replacing, in case another process created the file.
            if target.exists():raise ValueError('恢复期间目标文件已出现，未覆盖：'+str(target))
            temporary.replace(target)
        restored+=1
    result={'verified_files':len(seen),'restored_files':restored,'external_calls':0}
    print(json.dumps(result,ensure_ascii=False));return result
