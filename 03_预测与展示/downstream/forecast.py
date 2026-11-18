"""Rank known-future-positive observations versus unlabeled rows; never invent negative truth."""
import csv
from datetime import date
from pathlib import Path

import numpy as np
from sklearn.pipeline import make_pipeline
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LogisticRegression

from topic_analysis.common import ROOT, digest, write_json, write_csv

def run(data_directory=None, output_directory=None):
    from research_completion.revised_release import active_data,active_predictions
    data=Path(data_directory) if data_directory else active_data()
    output=Path(output_directory) if output_directory else active_predictions()
    output.mkdir(parents=True,exist_ok=True)
    path=data/'dyad_week_features.csv'
    with path.open(encoding='utf-8-sig') as stream:
        rows=list(csv.DictReader(stream))
    fields=[k for k in rows[0] if k.startswith(('candidate_article_count_','action_article_count_')) or '_mentions_' in k or k=='days_since_last_signal']
    def matrix(data):
        return np.array([[float(r[k]) if r[k] else np.nan for k in fields] for r in data])
    predictions=[]; audits=[]
    for split in ['validation','historical_test','latest_period_diagnostic']:
        test=[r for r in rows if r['time_split']==split]
        cutoff=min(r['as_of_date'] for r in test)
        train=[r for r in rows if r['as_of_date']<cutoff and r['label_window_end']<cutoff
               and r.get('label_available_date',r['label_window_end'])<cutoff
               and r['split_safe_for_evaluation']=='True' and r['label_observation'] in {'positive','unlabeled'}]
        y=np.array([int(r['label_observation']=='positive') for r in train])
        if len(set(y))<2:raise ValueError('Insufficient positive/unlabeled observations')
        model=make_pipeline(SimpleImputer(strategy='median',add_indicator=True),StandardScaler(),
                            LogisticRegression(C=1.0,class_weight='balanced',max_iter=2000,random_state=20261108))
        model.fit(matrix(train),y)
        scores=model.predict_proba(matrix(test))[:,1]
        audit={'test_split':split,'fit_cutoff':cutoff,'train_rows':len(train),'known_positive_train':int(y.sum()),
               'last_training_label_window':max(r['label_window_end'] for r in train),
               'last_training_label_available':max(r.get('label_available_date',r['label_window_end']) for r in train),
               'target':'observed_positive_selection_vs_unlabeled; not event occurrence probability',
               'train_identity_sha256':digest([(r['imposer_country_iso3'],r['target_country_iso3'],r['as_of_date']) for r in train])}
        assert audit['last_training_label_window']<cutoff
        week={}
        for r,score in zip(test,scores):week.setdefault(r['as_of_date'],[]).append((r,float(score)))
        hits=positives=eligible_weeks=0
        for day,members in sorted(week.items()):
            # Evaluate only complete, split-safe windows. Keep censored scores explicitly non-evaluable.
            safe=[(r,s) for r,s in members if r['split_safe_for_evaluation']=='True' and r['label_observation']!='right_censored']
            ranked=sorted(safe,key=lambda x:(-x[1],x[0]['imposer_country_iso3'],x[0]['target_country_iso3']))
            top={ (r['imposer_country_iso3'],r['target_country_iso3']) for r,s in ranked[:max(1,int(np.ceil(.1*len(ranked))))]}
            pos=[r for r,s in safe if r['label_observation']=='positive']
            if pos:
                eligible_weeks+=1;positives+=len(pos)
                hits+=sum((r['imposer_country_iso3'],r['target_country_iso3']) in top for r in pos)
            for r,score in members:
                predictions.append({'imposer_country_iso3':r['imposer_country_iso3'],'target_country_iso3':r['target_country_iso3'],
                    'as_of_date':day,'horizon_days':30,'observation_ranking_score':score,'risk_next30d':None,
                    'model_version':'observed-selection-logistic-v1','calibration_version':None,
                    'time_split':split,'fit_cutoff':cutoff,'label_observation':r['label_observation'],
                    'evaluation_eligible':r['split_safe_for_evaluation']=='True' and r['label_observation']!='right_censored',
                    'coverage_note':'Candidate sampling and missing outcomes: score is NOT calibrated event risk.'})
        audit.update(test_known_positive_rows=positives,positive_weeks=eligible_weeks,
                     known_positive_recall_at_top10pct=hits/positives if positives else None)
        audits.append(audit)
    write_csv(output/'predictions.csv',predictions)
    write_json(output/'predictions.json',predictions)
    write_json(output/'evaluation.json',{'features':fields,'folds':audits,'input_sha256':digest(path.read_bytes()),
        'data_directory':str(data),'version':data.parent.name,
        'true_negatives_created':0,'calibrated_risk_available':False,
        'boundary':'Ranking experiment only. Observed-selection labels are not true event negatives. Recall is conditional on known positives, not population performance.'})
    (output/'README.md').write_text('# 下游时间预测实验\n\n已运行三段历史时间诊断，词典、插补、标准化和分类器仅在各训练窗口拟合，训练标签窗口在测试起点前结束。\n\n辅助目标是区分“已观测正例记录”和“未标记记录”，不是把未标记当作真实负例。输出仅作排序诊断，risk_next30d保持空值，不用于校准风险或真实准确率。评价只报告已知正例在每周前10%候选中的召回，不报告无法验证的精确率。\n\n要得到可信的30天事件概率，仍需说明观测覆盖的正负面板或可验证的PU识别假设及校准数据；不能仅通过更换模型补足这些信息。\n',encoding='utf-8')
    print(output)


if __name__=='__main__':run()
