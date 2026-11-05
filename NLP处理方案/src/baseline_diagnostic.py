"""Fit vocabulary only on training folds; compare to legacy AI labels, not gold."""
import json
from pathlib import Path
import numpy as np
from sklearn.pipeline import make_pipeline
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.metrics import classification_report,accuracy_score
from batch_extract_v2 import ROOT,rows

def model():return make_pipeline(TfidfVectorizer(ngram_range=(1,2),max_features=18000,min_df=2,sublinear_tf=True),LogisticRegression(C=2,max_iter=1500,class_weight='balanced'))
def main():
    old={r['doc_id']:r for r in rows(ROOT/'data/assistant_annotations_1_500_canonical.jsonl')}
    data=[r for r in rows(ROOT/'data/candidates_1800.jsonl') if r['doc_id'] in old]
    x=np.array([(r.get('title') or '')+'\n'+r['text'] for r in data],dtype=object)
    y=np.array([int(old[r['doc_id']]['annotation']['article_labels']!=['unrelated']) for r in data])
    groups=np.array([(r.get('title') or r['doc_id']).lower().strip() for r in data])
    future=np.array([str(r.get('article_date',''))[:4]=='2026' for r in data]);pred=np.zeros(len(y),dtype=int)
    for train,test in StratifiedGroupKFold(n_splits=5,shuffle=True,random_state=20261104).split(x,y,groups):
        fitted=model().fit(x[train],y[train]);pred[test]=fitted.predict(x[test])
    fitted=model().fit(x[~future],y[~future]);fp=fitted.predict(x[future])
    report={'reference':'legacy assistant labels, not human gold','documents':len(data),'pipeline':'train-only TF-IDF + class-balanced logistic regression',
        'cv_type':'5-fold title-group-stratified diagnostic, not forecast backtest',
        'cv_accuracy':float(accuracy_score(y,pred)),'cv_report':classification_report(y,pred,output_dict=True,zero_division=0),
        'temporal_holdout_year':2026,'temporal_holdout_n':int(future.sum()),
        'temporal_holdout_accuracy':float(accuracy_score(y[future],fp)),
        'temporal_holdout_report':classification_report(y[future],fp,output_dict=True,zero_division=0),
        'feature_leakage_control':'The vectorizer is fitted independently within each training partition; no validation/future document is used to fit vocabulary or IDF.'}
    out=ROOT/'data/v2/baseline_reference500_diagnostic.json';out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k not in {'cv_report','temporal_holdout_report'}},ensure_ascii=False,indent=2))
if __name__=='__main__':main()
