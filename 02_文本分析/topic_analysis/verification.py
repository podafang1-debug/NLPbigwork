"""Validate a curated primary-source ledger; never promotes later evidence into past knowledge."""
from __future__ import annotations

from datetime import date
from pathlib import Path
from urllib.parse import urlparse

from .common import ROOT, read_json, read_jsonl, write_csv, write_json

ALLOWED_HOSTS={'www.whitehouse.gov','www.trademinister.gov.au','www.bis.gov'}


def evaluate(record):
    host=urlparse(record['source_url']).hostname
    if host not in ALLOWED_HOSTS or not record['source_url'].startswith('https://'):
        raise ValueError('Source must be an explicitly reviewed official HTTPS source')
    news=date.fromisoformat(record['news_available_date'])
    published=date.fromisoformat(record['source_published_date'])
    effective=record.get('official_effective_date')
    if effective:
        effective_date=date.fromisoformat(effective)
        if record.get('news_claim_stage') in {'in_force','relief'} and effective_date>news:
            raise ValueError('An announced future effective date cannot support an already-in-force claim')
    later=published>news
    supported=record['status'].startswith('core_event_supported')
    if later and supported:
        raise ValueError('Later source cannot confirm a claim as known at the news date')
    if record['status']=='news_signal_only_later_official_context' and not later:
        raise ValueError('Later-context label inconsistent with source publication date')
    if not record.get('unverified_parts'):
        raise ValueError('Verification must explicitly bound its scope')
    return {**record,'later_than_news':later,'core_event_supported':supported,
            'usable_as_news_date_official_evidence':supported and published<news,
            'same_day_requires_intraday_check':published==news,
            'independent_human_gold':False,'assignment_changed':False}


def build(output):
    output=Path(output)
    ledger=read_json(Path(__file__).with_name('official_verification.json'))
    findings={r['finding_id']:r for r in read_json(output/'research_report/findings_evidence.json')}
    articles={r['doc_id']:r for r in read_jsonl(output/'prepared/articles.jsonl')}
    verified=[]
    for record in ledger['cases']:
        finding=findings[record['finding_id']]
        if finding['doc_id']!=record['doc_id']:
            raise ValueError('Representative case changed; repeat official-source verification')
        if articles[record['doc_id']]['available_date']!=record['news_available_date']:
            raise ValueError('News date changed; repeat temporal checks')
        verified.append(evaluate(record))
    target=output/'verification'
    write_json(target/'official_cases.json',{'checked_on':ledger['checked_on'],'cases':verified,
        'boundary':'Three representative cases only. No claim that all articles or population coverage are validated.'})
    write_csv(target/'official_cases.csv',verified)
    lines=['# 三项代表案例的官方来源核验','',
           '核验日期：'+ledger['checked_on']+'。通过联网阅读官方页面核对后，以离线证据台账保存。程序检查链接范围、文章身份和日期逻辑，不能自动判定语义真实。','']
    for record in verified:
        lines += ['## '+record['finding_id'],'',record['report_wording'],'',
                  f"[官方来源：{record['source_title']}]({record['source_url']})",'',
                  f"官方发布日期：{record['source_published_date']}；新闻可用日期：{record['news_available_date']}。",'',
                  '未核实或不应外推：'+'；'.join(record['unverified_parts'])+'。','']
    lines += ['## 仍不能靠上网消除的限制','',
              '官方案例核验不替代独立人工主题评分，不能自动生成主题准确率。没有总体覆盖或抽样概率，也不能通过核对三个案例将样本份额变为总体发生率。未分配文章仍保留未知。']
    (target/'官方核验说明.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    return verified


if __name__=='__main__':
    build(ROOT/'02_文本分析/分析结果/主题分析_全量')
