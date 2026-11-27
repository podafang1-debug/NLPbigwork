"""Keyword baselines and chronological TF-IDF proxy against machine labels, not human truth."""
from collections import Counter
import json

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.metrics import precision_recall_fscore_support

from topic_analysis.common import ROOT, read_jsonl, write_csv, write_json, write_jsonl
from .attitudes import OUT


def run():
    data=ROOT/'02_文本分析/原始抽取/交付包/data'
    articles=read_jsonl(data/'articles.jsonl')
    texts={r['doc_id']:r.get('display_text') or r['text'] for r in read_jsonl(data/'article_texts.jsonl')}
    lineage=read_jsonl(ROOT/'02_文本分析/分析结果/上游接入核验/lineage.jsonl')
    source_lines={n:r['doc_id'] for r in lineage for n in r['matched_source_lines']}
    kw={}
    with (ROOT/'01_数据准备/上游语料/数据/sanction_articles.jsonl').open(encoding='utf-8') as f:
        for n,line in enumerate(f,1):
            if n in source_lines:
                r=json.loads(line);kw[source_lines[n]]=int(r.get('kw_hits') or 0)
    rows=[];metrics=[]
    for split in ['validation','historical_test','latest_period_diagnostic']:
        test=[a for a in articles if a['model_time_split']==split and a.get('temporal_eligible')]
        if not test:continue
        cutoff=min(a['available_date'] for a in test)
        train=[a for a in articles if a.get('available_date') and a['available_date']<cutoff and a.get('temporal_eligible')]
        model=make_pipeline(TfidfVectorizer(stop_words='english',ngram_range=(1,2),max_features=30000,min_df=2),
                            LogisticRegression(C=1.,class_weight='balanced',max_iter=2000,random_state=20261108))
        y=[int(a['action_count']>0) for a in train]
        model.fit([texts[a['doc_id']] for a in train],y)
        scores=model.predict_proba([texts[a['doc_id']] for a in test])[:,1]
        truth=[int(a['action_count']>0) for a in test]
        methods={'kw_hits_at_least1':[int(kw[a['doc_id']]>=1) for a in test],
                 'kw_hits_at_least3':[int(kw[a['doc_id']]>=3) for a in test],
                 'tfidf_logistic':[int(s>=.5) for s in scores]}
        for name,pred in methods.items():
            p,r,f1,_=precision_recall_fscore_support(truth,pred,average='binary',zero_division=0)
            metrics.append({'split':split,'method':name,'n_train':len(train),'n_test':len(test),
                'fit_cutoff':cutoff,'train_available_date_max':max(a['available_date'] for a in train),
                'machine_reference_precision':float(p),'machine_reference_recall':float(r),'machine_reference_f1':float(f1)})
        for a,s in zip(test,scores):
            rows.append({'doc_id':a['doc_id'],'split':split,'kw_hits':kw[a['doc_id']],
                         'kw_at_least1':kw[a['doc_id']]>=1,'kw_at_least3':kw[a['doc_id']]>=3,
                         'tfidf_machine_label_score':float(s),'has_retained_action_machine_reference':a['action_count']>0})
    write_jsonl(OUT/'authenticity/heldout_predictions.jsonl',rows)
    write_csv(OUT/'authenticity/关键词与文本基线.csv',metrics)
    write_json(OUT/'authenticity/evaluation.json',{'metrics':metrics,'machine_label_counts':dict(Counter(a['action_count']>0 for a in articles)),
        'human_gold_accuracy':None,'reference':'Any retained government economic action, including historical and out-of-core actions.',
        'boundary':'Temporal agreement with existing machine action annotations. Does not measure factual accuracy or core7 policy occurrence.'})


if __name__=='__main__':run()
