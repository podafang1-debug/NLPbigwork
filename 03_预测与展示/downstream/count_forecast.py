"""Temporal count forecasts of the frozen observed corpus; not population event risk."""
import csv
from collections import Counter, defaultdict
from pathlib import Path
from datetime import date, timedelta

import numpy as np
from sklearn.linear_model import PoissonRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.impute import SimpleImputer
from sklearn.metrics import mean_absolute_error, mean_poisson_deviance

from topic_analysis.common import ROOT, digest, read_jsonl, write_csv, write_json
from research_completion.attitudes import OUT

from .contracts import CORE, PHASES
END = '2026-09-30'


def between(events, left, right):
    return sum(left < e['first_available_date'] <= right for e in events)


def block_interval(errors, seed=20261108, repeats=300):
    """Five-week moving blocks on weekly mean losses; descriptive, not population CI."""
    values = np.asarray(errors, dtype=float)
    if len(values) < 5:
        return None
    rng = np.random.default_rng(seed)
    draws = []
    for _ in range(repeats):
        sampled = []
        while len(sampled) < len(values):
            start = int(rng.integers(0, len(values)-4))
            sampled.extend(values[start:start+5])
        draws.append(float(np.mean(sampled[:len(values)])))
    return [float(x) for x in np.quantile(draws, [.025,.975])]


def run(data_directory=None, output_directory=None):
    from research_completion.revised_release import active_data
    data=Path(data_directory) if data_directory else active_data()
    folder=Path(output_directory) if output_directory else data.parent/'count_forecast' if data!=ROOT/'02_文本分析/原始抽取/交付包/data' else OUT/'count_forecast'
    with (data / 'dyad_week_features.csv').open(encoding='utf-8-sig') as f:
        rows = [r for r in csv.DictReader(f) if r['imposer_country_iso3'] in CORE
                and r['target_country_iso3'] in CORE and r['imposer_country_iso3'] != r['target_country_iso3']]
    events = [e for e in read_jsonl(data / 'policy_events.jsonl') if e['source'] in CORE and e['target'] in CORE
              and e['source'] != e['target'] and e.get('temporal_eligible') and e.get('first_available_date')]
    by_pair = defaultdict(list)
    for e in events:
        by_pair[(e['source'],e['target'],e['phase'])].append(e)
    monthly = Counter((e['first_available_date'][:7],e['source'],e['target'],e['phase']) for e in events)
    write_csv(folder / '月度已收录事件.csv', [{'month': k[0], 'source': k[1], 'target': k[2], 'phase': k[3], 'observed_events': n}
              for k,n in sorted(monthly.items())])
    news_fields = [f for f in rows[0] if f.startswith('candidate_article_count_')]
    text_fields = [f for f in rows[0] if '_mentions_' in f or f.startswith('action_article_count_')]
    if not news_fields:raise ValueError('Candidate news counts missing; rebuild current features')
    from .integration import SemanticFeatures
    semantic=SemanticFeatures(data)
    semantic_by_split={};semantic_audit=[]
    for split in ['validation','historical_test','latest_period_diagnostic']:
        cutoff=min(r['as_of_date'] for r in rows if r['time_split']==split)
        fields,values,audit=semantic.transform_fold(rows,cutoff)
        semantic_by_split[split]=(fields,values);semantic_audit.append(audit)
    forecasts, metrics = [], []
    for phase in PHASES:
        enriched = []
        for r in rows:
            day = date.fromisoformat(r['as_of_date'])
            members = by_pair[(r['imposer_country_iso3'],r['target_country_iso3'],phase)]
            past = {f'past_events_{window}d': between(members, (day-timedelta(days=window)).isoformat(), day.isoformat())
                    for window in [7,30,90]}
            end = (day+timedelta(days=30)).isoformat()
            enriched.append({**r, **past, 'observed_count_next30d': between(members,day.isoformat(),end),
                             'label_window_end': end, 'complete': end <= END})
        for split in ['validation','historical_test','latest_period_diagnostic']:
            semantic_fields,semantic_values=semantic_by_split[split]
            fold_rows=[{**r,**v} for r,v in zip(enriched,semantic_values)]
            test = [r for r in fold_rows if r['time_split'] == split and r['complete']
                    and r['split_safe_for_evaluation'] == 'True']
            cutoff = min(r['as_of_date'] for r in enriched if r['time_split'] == split)
            train = [r for r in fold_rows if r['as_of_date'] < cutoff and r['label_window_end'] < cutoff and r['complete']]
            y = np.asarray([r['observed_count_next30d'] for r in train])
            truth = np.asarray([r['observed_count_next30d'] for r in test])
            lag_fields = ['past_events_7d','past_events_30d','past_events_90d']
            features = {'poisson_event_lags': lag_fields,
                        'poisson_news': lag_fields + news_fields,
                        'poisson_reliable_signals':lag_fields+news_fields+['reliable_action_mentions_30d'],
                        'poisson_structured_signals': lag_fields + news_fields + text_fields,
                        'poisson_semantic_signals':lag_fields+news_fields+text_fields+semantic_fields}
            for method in ['training_mean','trailing_90d'] + list(features):
                used = features.get(method, [])
                def matrix(items):
                    return np.asarray([[float(r[k]) if r[k] != '' else np.nan for k in used] for r in items])
                if method == 'training_mean' or not y.sum():
                    prediction = np.repeat(max(float(y.mean()),1e-9),len(test))
                elif method == 'trailing_90d':
                    prediction = np.asarray([max(r['past_events_90d']/3,1e-9) for r in test])
                else:
                    model = make_pipeline(SimpleImputer(strategy='median',add_indicator=True), StandardScaler(),
                                          PoissonRegressor(alpha=1.0,max_iter=1000,tol=1e-7))
                    model.fit(matrix(train), y)
                    prediction = model.predict(matrix(test))
                if not np.isfinite(prediction).all() or (prediction <= 0).any():
                    raise ValueError('Nonfinite/nonpositive count forecasts')
                weeks = defaultdict(list)
                for r, actual, pred in zip(test, truth, prediction):
                    weeks[r['as_of_date']].append(abs(float(actual-pred)))
                    forecasts.append({'source':r['imposer_country_iso3'], 'target':r['target_country_iso3'],
                                      'as_of_date':r['as_of_date'],'phase':phase,'method':method,
                                      'observed_count':int(actual),'expected_observed_count':float(pred),
                                      'fit_cutoff':cutoff,'split':split,'event_risk_probability':None})
                metrics.append({'phase':phase,'split':split,'method':method,'train_rows':len(train),'test_rows':len(test),
                    'train_label_end_max':max(r['label_window_end'] for r in train),'test_start':cutoff,
                    'test_observed_count_sum_over_overlapping_windows':int(truth.sum()),
                    'mae':float(mean_absolute_error(truth,prediction)),
                    'nonzero_target_mae':float(np.abs(truth[truth>0]-prediction[truth>0]).mean()) if (truth>0).any() else None,
                    'zero_target_mae':float(np.abs(prediction[truth==0]).mean()) if (truth==0).any() else None,
                    'poisson_deviance':float(mean_poisson_deviance(truth,prediction)),
                    'mean_week_loss_block_interval':block_interval([np.mean(weeks[d]) for d in sorted(weeks)]),
                    'features':used,'hyperparameters_fixed':True})
        print(f'Count forecast complete: {phase}',flush=True)
    write_csv(folder / '预测明细.csv',forecasts)
    write_csv(folder / '方法比较.csv',metrics)
    write_json(folder / 'evaluation.json',{'metrics':metrics,'core7_temporally_eligible_observed_events':len(events),
        'input_sha256':digest((data/'policy_events.jsonl').read_bytes()),
        'feature_input_sha256':digest((data/'dyad_week_features.csv').read_bytes()),
        'data_directory':str(data),'version':data.parent.name,
        'target':'Number of qualifying events registered in this frozen, sampled corpus within (as_of, as_of+30d].',
        'zero_meaning':'No registered event in this corpus; not evidence of no real event.',
        'time_basis':'first_available_date; model-derived discovery date, not verified occurrence date',
        'news_feature_basis':'Candidate articles assigned through upstream retrieval directions; independent of extracted actions.',
        'structured_feature_basis':'Action-bearing article counts and extracted action mentions; separate from candidate-news counts.',
        'semantic_folds':semantic_audit,
        'phases':PHASES,'event_risk_available':False,
        'limitations':['Candidate sampling and missing news change observation rates.',
                       'Future 30-day windows overlap; sums are not distinct event counts.',
                       'Frozen pretrained extraction/embeddings may contain hindsight; these are retrospective diagnostics.',
                       'Five-week block intervals summarize dataset loss variability, not population uncertainty.']})
    return metrics


if __name__ == '__main__':
    run()
