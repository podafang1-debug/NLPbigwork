"""Cross-stage lineage and fold-local semantic predictors; no external calls."""
import bisect
from collections import Counter, defaultdict
from datetime import date, timedelta

from topic_analysis.common import digest, read_json, read_jsonl, write_json


def processing_summary(data):
    articles = read_jsonl(data/'articles.jsonl')
    actions = read_jsonl(data/'policy_actions.jsonl')
    events = read_jsonl(data/'policy_events.jsonl')
    from .contracts import CORE
    core = [e for e in events if e['source'] in CORE and e['target'] in CORE and e['source'] != e['target']]
    supplement = {a['doc_id'] for a in articles if 'annotation_origin' in a}
    counts = read_json(data.parent/'manifest.json')['counts']
    return {'data_version':data.parent.name, 'counts':counts,
        'original_articles':len(articles)-len(supplement), 'supplement_articles':len(supplement),
        'graph_actions':sum(a['graph_eligible'] for a in actions), 'core7_events':len(core),
        'count_target_events':sum(e['temporal_eligible'] for e in core),
        'ranking_positive_events':sum(e['strict_outcome_eligible'] and e['phase']=='new_or_upgrade' for e in core),
        'exclusions':dict(Counter(reason for a in actions for reason in a.get('graph_exclusion_reasons',[]))),
        'exclusion_counts_overlap':True,
        'lineage':'upstream_event_ids → doc_id → action_id → event_id → directed country pair / as_of_date',
        'roles':{'01':'队友一：上游事件和新闻语料', '02':'队友二：原始抽取和全量补标；后续主题、语义分析与审核修正另列', '03':'数据整合、时间特征、预测和展示'},
        'ranking_target':'七国日期明确的新增／升级事件正例与未标记记录的观测排序',
        'count_target':'七国日期合格事件在未来30天内首次被当前语料收录的数量，分新增、准备、缓和',
        'time_basis':'特征使用 available_date；计数使用 first_available_date；排序标签使用明确政策日期并检查标签可用时间'}


class SemanticFeatures:
    """Frozen pretrained document vectors, SVD fitted only before each fold cutoff.

    Clustering assignments and sentiment/stance prototypes are never predictors.
    Upstream directions are retrieval associations, not verified action directions.
    """
    def __init__(self, data):
        import numpy as np
        from research_completion.full_corpus import topic_root
        folder = topic_root(data)/'experiments/semantic_document'
        units = read_jsonl(folder/'units.jsonl')
        vectors = np.load(folder/'features.npy', allow_pickle=False)
        if len(units) != len(vectors) or len({u['doc_id'] for u in units}) != len(units):
            raise ValueError('Semantic vectors must map one-to-one to document IDs')
        articles = {a['doc_id']:a for a in read_jsonl(data/'articles.jsonl')}
        selected = [(i, articles[u['doc_id']]) for i,u in enumerate(units)
                    if u['doc_id'] in articles and articles[u['doc_id']].get('temporal_eligible')
                    and articles[u['doc_id']].get('available_date')]
        self.articles = [a for _,a in selected]
        self.vectors = vectors[[i for i,_ in selected]]
        if not np.isfinite(self.vectors).all():raise ValueError('Nonfinite semantic vectors')
        self.source = {name:digest((folder/name).read_bytes()) for name in ['units.jsonl','features.npy']}

    def transform_fold(self, rows, cutoff):
        import numpy as np
        from sklearn.decomposition import TruncatedSVD
        indices = [i for i,a in enumerate(self.articles) if a['available_date'] < cutoff]
        if len(indices) < 8:raise ValueError('Insufficient training documents for semantic reduction')
        model = TruncatedSVD(n_components=8, random_state=20261118)
        model.fit(self.vectors[indices])
        reduced = model.transform(self.vectors)
        pairs = defaultdict(list)
        for a,v in zip(self.articles,reduced):
            for pair in set(a.get('upstream_directed_pairs',[])):
                pairs[pair].append((a['available_date'],v))
        series = {}
        for pair,values in pairs.items():
            values.sort(key=lambda v:v[0]);series[pair]=([v[0] for v in values],
                np.vstack([np.zeros(8),np.cumsum([v[1] for v in values],axis=0)]))
        fields = ['semantic_coverage_30d']+[f'semantic_mean_{i}_30d' for i in range(8)]+[f'semantic_change_{i}_30d' for i in range(8)]
        result = []
        for row in rows:
            dates,sums = series.get(row['imposer_country_iso3']+'->'+row['target_country_iso3'],([],np.zeros((1,8))))
            t = date.fromisoformat(row['as_of_date'])
            right = bisect.bisect_right(dates,t.isoformat())
            left = bisect.bisect_right(dates,(t-timedelta(days=30)).isoformat())
            previous = bisect.bisect_right(dates,(t-timedelta(days=60)).isoformat())
            mean = (sums[right]-sums[left])/max(1,right-left)
            prev = (sums[left]-sums[previous])/max(1,left-previous)
            result.append(dict(zip(fields,[right-left,*mean,*(mean-prev)])))
        audit = {'fit_cutoff':cutoff,'fit_documents':len(indices),
            'last_fit_document_date':max(self.articles[i]['available_date'] for i in indices),
            'fit_document_ids_sha256':digest(sorted(self.articles[i]['doc_id'] for i in indices)),
            'dimensions':8,'source_sha256':self.source,
            'basis':'Frozen pretrained vectors; fold-local SVD; trailing available-date windows only; no full-corpus cluster labels.'}
        return fields,result,audit
