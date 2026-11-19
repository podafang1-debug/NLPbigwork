'use strict';
const labelsStatus={proposed:'提出建议',threatened:'威胁',announced:'已宣布',implemented:'已实施',modified:'已调整',removed:'已解除',historical:'历史记录',suspended:'已暂停',delayed:'已推迟'};
const labelsConfidence={high:'高',medium:'中',low:'低'};
function renderEventFields(e,d){
  const section=document.createElement('section');section.className='event-fields';
  const records=[['措施状态',labelsStatus[e.status]||e.status],['产品或行业',(e.industry_or_product||[]).join('、')||'原文未明确'],
    ['生效日期',(e.effective_dates||[]).join('、')||'原文未明确'],['证据等级',labelsConfidence[e.confidence_grade]||e.confidence_grade],
    ['日期依据',e.label_date_basis==='explicit_policy_date'?'原文明确的政策日期':'首次报道日期代理，不能等同于政策发生日'],
    ['政府层级',(e.government_levels||[]).includes('provincial')?'省级准备信号，按所属国汇总':'来源未另标省级层次']];
  for(const [key,value] of records)el('p',key+'：'+value,section);
  d.insertBefore(section,d.children[1]||null);
}
(async()=>{
 const health=await api('/v1/health');
 const version=el('p','数据版本 '+health.data_version+' · '+health.events+'个事件 · '+health.articles+'篇文章');
 version.id='data-version';document.querySelector('main').prepend(version);
 const panel=el('section',undefined,document.querySelector('main'));panel.className='panel';panel.id='course-analysis';
 el('h2','课程分析结果',panel);
 const summary=await api('/v1/analysis');
 el('p','当前全量文档为'+summary.counts.articles+'篇；主题分析合格全文为'+summary.clean_statistic_articles+'篇；立场结论采用'+summary.stance_case_count+'个明确审核案例。图中60篇主题审核属于历史版本，不评价全量重训结果。',panel);
 const link=el('a','打开完整分析与主题证据页面',panel);link.href='/coursework/index.html';
 for(const [file,label] of [['topic_review.png','主题方法审核比较'],['count_mae.png','计数预测方法比较'],['forecast_curve.png','代表国家对预测曲线'],['stance_cases.png','已审核立场案例分布']]){
   el('h3',label,panel);const img=el('img',undefined,panel);img.src='/coursework/'+file;img.alt=label;img.style.maxWidth='100%';
 }
 const topics=await api('/v1/topics');const topicPanel=el('section',undefined,panel);topicPanel.id='topic-summaries';el('h3','主题简介与逐字证据',topicPanel);
 for(const t of topics.items){
   const item=el('details',undefined,topicPanel);el('summary',t.method+' · '+t.label,item);el('p',t.summary,item);
   for(const example of t.examples){el('blockquote',example.quote,item);el('small',example.title,item)}
 }
})().catch(fail);

(async()=>{
 const data=await api('/v1/processing');
 const panel=el('section');panel.className='panel';panel.id='processing-summary';
 el('h2','三步数据接入概况',panel);
 el('p','队友一提供上游事件和新闻；队友二提供原始抽取与补标；后续完成语义分析、整合、预测与展示。',panel);
 el('p',data.original_articles+'篇原始标注 + '+data.supplement_articles+'篇补标 → '+data.counts.actions+'条动作 → '+data.graph_actions+'条准入动作 → '+data.counts.events+'个归并事件 → '+data.counts.features+'行周特征',panel);
 el('p','七国事件'+data.core7_events+'个；计数任务使用'+data.count_target_events+'个日期合格事件；排序任务使用'+data.ranking_positive_events+'个日期明确的新增／升级正例事件。',panel);
 const detail=el('details',undefined,panel);el('summary','查看动作未进入事件图的原因（同一动作可有多个原因）',detail);
 const reasons={outside_graph_scope_or_unknown:'超出展示国家范围或方向不明确',target_outside_pacific_or_unknown:'目标超出范围或未知',imposer_outside_pacific_or_unknown:'施加方超出范围或未知',historical_or_context_only:'历史回顾或背景信息',economic_instrument_not_specified:'未明确经济措施',low_evidence_confidence:'证据置信度低',conditional_or_negated:'条件性或否定描述',coursework_review_exclusion:'课程审核排除',assistant_source_review_exclusion:'原文核对后排除',self_dyad:'同一国家内部关系',announcement_date_after_article:'宣布日晚于文章日期',limited_text_evidence:'仅片段或标题证据',historical_or_enforcement_not_new_policy:'历史或执法行为，非新政策',historical_interval_relief_not_new_announcement:'历史缓和区间，非新宣布'};
 for(const [reason,n] of Object.entries(data.exclusions))el('p',(reasons[reason]||'其他质量限制')+'：'+n,detail);
 document.querySelector('main').insertBefore(panel,document.querySelector('main').firstChild);
})().catch(fail);
