"""Exercise a fresh checkout export without borrowing the local ignored corpus."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from topic_analysis.common import ROOT, read_json, write_json


def run(destination, rebuild=True):
    destination=Path(destination).resolve()
    if destination.exists():raise ValueError('干净验收目录必须不存在，避免覆盖已有文件')
    pointer=read_json(ROOT/'03_预测与展示/运行结果/active.json')
    version=pointer['version'];active_prefix='03_预测与展示/运行结果/'+version+'/'
    raw=subprocess.check_output(['git','ls-files','-z','--cached','--others','--exclude-standard'],cwd=ROOT)
    names=sorted({name.decode('utf-8') for name in raw.split(b'\0') if name})
    destination.mkdir(parents=True)
    copied=0
    for name in names:
        if name.startswith('03_预测与展示/运行结果/') and not (name.startswith(active_prefix) or name.endswith('/active.json') or name.endswith('/最终检查.json')):continue
        source=ROOT/name
        if not source.is_file():continue
        target=destination/name
        target.parent.mkdir(parents=True,exist_ok=True)
        if source.suffix=='.zip':
            # Archives are immutable by content hash; hardlinks save test disk space.
            try:os.link(source,target)
            except OSError:shutil.copy2(source,target)
        elif source.suffix in {'.py','.js','.mjs','.html','.md'}:
            target.write_bytes(source.read_bytes().replace(b'\r\n',b'\n'))
        else:shutil.copy2(source,target)
        copied+=1
    original=destination/'02_文本分析/原始抽取/交付包/data/articles.jsonl'
    supplement=destination/'02_文本分析/全量补标/candidates_remaining.jsonl'
    manifest=read_json(destination/active_prefix/'manifest.json')
    vectors=destination/manifest['topic_directory'].replace('\\','/')/'experiments/semantic_document/features.npy'
    if any(p.exists() for p in [original,supplement,vectors]):
        raise ValueError('干净副本意外携带被忽略的工作数据，无法验证真实恢复')
    env=os.environ.copy();env.pop('PYTHONPATH',None)
    env.update(PYTHONNOUSERSITE='1',HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',LOKY_MAX_CPU_COUNT='8')
    def execute(args):
        result=subprocess.run([sys.executable,'-X','utf8',*args],cwd=destination,env=env,
            capture_output=True,text=True,encoding='utf-8',timeout=600)
        if result.returncode:raise RuntimeError('干净验收失败：'+str(args)+'\n'+result.stdout+'\n'+result.stderr)
        return result.stdout
    first=execute(['-S','run.py','restore-data']);print('Clean export restored.',flush=True)
    second=execute(['-S','run.py','restore-data'])
    if json.loads(second.strip().splitlines()[-1])['restored_files']!=0:raise ValueError('第二次恢复不应改写文件')
    execute(['-S','run.py','verify'])
    execute(['-S','-c','import run; from downstream.server import Store; s=Store(); '
        'assert s.query("/v1/processing",{})["counts"]["articles"]>0; '
        'assert s.query("/v1/count-predictions",{})["items"]; '
        'assert s.query("/v1/predictions",{})["items"]'])
    if rebuild:execute(['run.py','rebuild']);print('Clean export rebuilt offline.',flush=True)
    restored=read_json(destination/'03_预测与展示/运行结果/active.json')
    if restored['version']!=version:raise ValueError('仅更换检出路径或换行符不应生成不同版本')
    result={'passed':True,'data_version':version,'copied_files':copied,
        'ignored_inputs_absent_before_restore':True,'source_checkout_line_endings':'LF',
        'restore':json.loads(first.strip().splitlines()[-1]),'idempotent_restore':True,
        'stdlib_verify_and_store':True,'offline_rebuild':rebuild,'version_unchanged':True,
        'destination':str(destination),'scope':'Git delivery export; no .venv, .gpu_runtime or ignored local data copied.'}
    write_json(ROOT/active_prefix/'coursework/clean_restore_acceptance.json',result)
    print(json.dumps(result,ensure_ascii=False),flush=True)
    return result
