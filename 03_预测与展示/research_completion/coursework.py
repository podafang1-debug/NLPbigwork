"""Coursework entry point. Demo/verify require only the Python standard library."""
import argparse
import csv
import hashlib
import json
import os
import shutil
import sys
import zipfile
from pathlib import Path
from topic_analysis.common import ROOT,read_json,read_jsonl,write_json,digest
from .revised_release import active_data,active_predictions,BASE,HOME

def verify(data_only=True):
    data=active_data();directory=data.parent;manifest=read_json(directory/'manifest.json')
    for name,value in manifest['source_sha256'].items():
        if digest((BASE/name).read_bytes())!=value:raise ValueError('Frozen source changed: '+name)
    actions=read_jsonl(data/'policy_actions.jsonl');events=read_jsonl(data/'policy_events.jsonl')
    texts={r['doc_id']:r['text'] for r in read_jsonl(data/'article_texts.jsonl')};linked={a['action_id']:a for a in actions}
    for a in actions:
        for q in a['action']['evidence']:
            if texts[a['doc_id']][q['start']:q['end']]!=q['quote']:raise ValueError('Action quote mismatch')
    for e in events:
        for aid in e['action_ids']:
            a=linked[aid]
            if not a['graph_eligible'] or a['event_id']!=e['event_id'] or a['phase']!=e['phase']:raise ValueError('Event action mismatch')
        for ev in e['evidence']:
            raw=texts[ev['doc_id']].encode('utf-16-le')
            for q in ev['quotes']:
                if raw[q['start_utf16']*2:q['end_utf16']*2].decode('utf-16-le')!=q['quote']:raise ValueError('UTF16 mismatch')
    ranking=read_json(active_predictions()/'evaluation.json');counts=read_json(directory/'count_forecast/evaluation.json')
    sha=digest((data/'dyad_week_features.csv').read_bytes())
    if ranking['input_sha256']!=sha or counts['feature_input_sha256']!=sha:raise ValueError('Forecast feature mismatch')
    if counts['input_sha256']!=digest((data/'policy_events.jsonl').read_bytes()):raise ValueError('Count event mismatch')
    for t in read_json(directory/'coursework/主题摘要与证据.json'):
        for ex in t['examples']:
            if texts[ex['doc_id']][ex['start']:ex['end']]!=ex['quote']:raise ValueError('Summary evidence mismatch')
    summary=read_json(directory/'coursework/summary.json')
    if summary['version']!=directory.name or summary['counts']!=manifest['counts']:
        raise ValueError('Summary and release versions differ')
    for m in summary['reviewed_topic_methods']:
        if sum(m[k] for k in ['supported','partial','unsupported','unassigned'])!=60:raise ValueError('Review denominator mismatch')
    if len(read_json(directory/'coursework_dispositions.json')['candidate_dispositions'])!=3:raise ValueError('Candidate disposition incomplete')
    with (data/'dyad_week_features.csv').open(encoding='utf-8-sig') as stream:
        features=list(csv.DictReader(stream))
    if any(r['label_observation']!='positive' and r['label_next30d'] for r in features):raise ValueError('Unknown changed to truth')
    if not features or 'candidate_article_count_7d' not in features[0] or 'action_article_count_7d' not in features[0]:
        raise ValueError('Candidate news and action-bearing news counts must be separate')
    attitudes=read_jsonl(directory/'attitudes/action_attitudes.jsonl')
    reviewed={r['action_id'] for r in attitudes if r.get('stance_reviewed')}
    cases=read_jsonl(directory/'coursework/立场案例.jsonl')
    if {r['action_id'] for r in cases}!=reviewed or len(cases)!=summary['stance_case_count']:
        raise ValueError('Stance case statistics include unreviewed actions')
    if manifest.get('scope')=='full_available_evidence':
        annotations=read_jsonl(data/'annotations.jsonl')
        article_ids={r['doc_id'] for r in read_jsonl(data/'articles.jsonl')}
        if len(annotations)!=12243 or {r['doc_id'] for r in annotations}!=article_ids:
            raise ValueError('Full-corpus annotation coverage incomplete')
        for name,expected in [('source_article_coverage.jsonl',24046),('source_event_coverage.jsonl',40022)]:
            if len(read_jsonl(data/name))!=expected:raise ValueError('Full upstream inventory incomplete: '+name)
        from .full_corpus import topic_root
        topic_out=topic_root(data);acceptance=read_json(topic_out/'acceptance.json')
        if not acceptance['passed'] or len(acceptance['experiments_checked'])!=5:
            raise ValueError('Full-corpus topic methods incomplete')
        if any(r['articles']!=summary['frozen_topic_articles'] for r in acceptance['experiments_checked'].values()):
            raise ValueError('Topic methods do not cover current full-text input')
    if manifest.get('fingerprint_schema')=='normalized-text-v2':
        lineage=read_jsonl(data/'lineage.jsonl')
        if {r['doc_id'] for r in lineage}!=article_ids or len(lineage)!=len(article_ids):
            raise ValueError('Article lineage coverage mismatch')
        recorded={a['action_id']:a['event_id'] for r in lineage for a in r['actions']}
        if recorded!={a['action_id']:a['event_id'] for a in actions}:raise ValueError('Lineage action/event mismatch')
        for fold in counts['semantic_folds']:
            if fold['last_fit_document_date']>=fold['fit_cutoff']:raise ValueError('Semantic reduction used future documents')
        from .git_largefiles import sha
        vector_folder=topic_root(data)/'experiments/semantic_document'
        current={name:sha(vector_folder/name) for name in ['units.jsonl','features.npy']}
        if any(fold['source_sha256']!=current for fold in counts['semantic_folds']):
            raise ValueError('Semantic vector inputs changed')
        if len(counts['metrics'])!=63:raise ValueError('Seven-method count forecast incomplete')
    result={'passed':True,'data_version':directory.name,'counts':manifest['counts'],'source_quotes_verified':True,
            'prediction_input_versions_verified':True,'data_only':data_only,'external_model_calls':0}
    write_json(directory/'coursework/program_acceptance.json',result);print(json.dumps(result,ensure_ascii=False));return result


def rebuild():
    os.environ.setdefault('LOKY_MAX_CPU_COUNT','8')
    runtime=ROOT/'.gpu_runtime'
    if (runtime/'torch').is_dir() and str(runtime) not in sys.path:sys.path.insert(0,str(runtime))
    from .revised_release import build,using_release,publish_release
    from downstream.forecast import run as rank
    from downstream.count_forecast import run as count
    from .final_checks import run as final
    data=build()
    with using_release(data):
        from .full_corpus import prepare_topics
        from topic_analysis.common import read_json
        from topic_analysis.experiments import run as topics
        from topic_analysis.validation import validate
        topic_out=prepare_topics(data);cfg=read_json(topic_out/'effective_config.json')
        if not (topic_out/'acceptance.json').exists():topics(cfg)
        validate(cfg)
        rank();count();final(write_global=False);verify(data_only=True)
    publish_release(data)


def package(destination=None):
    verify(data_only=True)
    data=active_data();version=data.parent.name
    target=Path(destination) if destination else ROOT/'程序交付/课程程序.zip'
    paths=[]
    roots=['03_预测与展示/topic_analysis','03_预测与展示/research_completion','03_预测与展示/downstream','02_文本分析/原始抽取/交付包',
           '02_文本分析/分析结果/主题分析_全量','02_文本分析/分析结果/研究框架补全','02_文本分析/分析结果/上游接入核验',
           '01_数据准备/上游语料','02_文本分析/全量补标','02_文本分析/分析结果/主题分析_全语料','03_预测与展示/运行结果/'+version]
    omit={'__pycache__','.pytest_cache','.git','.venv','.gpu_runtime','reprepared'}
    for folder in roots:
        for current,dirs,names in os.walk(ROOT/folder):
            dirs[:]=[d for d in dirs if d not in omit]
            for name in names:
                p=Path(current)/name
                if p.suffix in {'.pyc','.zip','.validated'} or name.startswith('.') or name in {'验收调试.png','压缩包校验.json'}:continue
                if name=='预测明细.csv' and not p.is_relative_to(data.parent):continue
                paths.append(p)
    for name in ['README.md','01_数据准备/README.md','02_文本分析/README.md','03_预测与展示/README.md','run.py','开始演示.cmd','重建结果.cmd','requirements-coursework.txt','restore_coursework.py','03_预测与展示/运行结果/active.json']:
        paths.append(ROOT/name)
    paths=sorted(set(paths));file_manifest={str(p.relative_to(ROOT)).replace('\\','/'):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    target.parent.mkdir(exist_ok=True,parents=True)
    with zipfile.ZipFile(target,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as archive:
        for p in paths:archive.write(p,str(p.relative_to(ROOT)).replace('\\','/'))
        archive.writestr('PACKAGE_MANIFEST.json',json.dumps({'data_version':version,'files':file_manifest},ensure_ascii=False,indent=2))
        archive.writestr('verify_package.py',PACKAGE_VERIFIER)
    # Verify the actual bytes inside the archive before reporting success.
    with zipfile.ZipFile(target) as archive:
        for name,value in file_manifest.items():
            if hashlib.sha256(archive.read(name)).hexdigest()!=value:raise ValueError('Archive verification failed: '+name)
    receipt={'archive':target.name,'files':len(paths),'bytes':target.stat().st_size,'sha256':hashlib.sha256(target.read_bytes()).hexdigest(),
             'data_version':version,'archive_contents_verified':True,'model_weights_included':False}
    write_json(target.parent/'压缩包校验.json',receipt);print(json.dumps(receipt,ensure_ascii=False));return target


PACKAGE_VERIFIER='''import hashlib,json\nfrom pathlib import Path\nroot=Path(__file__).resolve().parent\nmanifest=json.loads((root/'PACKAGE_MANIFEST.json').read_text(encoding='utf-8'))\nfor name,expected in manifest['files'].items():\n    target=(root/name).resolve()\n    if not target.is_relative_to(root):raise ValueError('Invalid package path')\n    if hashlib.sha256(target.read_bytes()).hexdigest()!=expected:raise ValueError('File changed: '+name)\nprint('Verified',len(manifest['files']),'files; version',manifest['data_version'])\n'''


def main():
    parser=argparse.ArgumentParser();parser.add_argument('command',choices=['demo','rebuild','verify','package']);parser.add_argument('--port',type=int,default=8765);parser.add_argument('--data-only',action='store_true',help='Compatibility option; program verification is the default');args=parser.parse_args()
    if args.command=='demo':
        from downstream.server import Store,handler
        from http.server import ThreadingHTTPServer
        print(f'Open http://127.0.0.1:{args.port} (local read-only coursework demo)',flush=True)
        ThreadingHTTPServer(('127.0.0.1',args.port),handler(Store())).serve_forever()
    elif args.command=='rebuild':rebuild()
    elif args.command=='verify':verify()
    else:package()


if __name__=='__main__':main()
