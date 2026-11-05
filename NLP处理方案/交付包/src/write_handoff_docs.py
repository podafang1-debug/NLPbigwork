"""Write the course-module report and software/algorithm/UI integration contract."""
import hashlib
import json
import shutil
from pathlib import Path
from batch_extract_v2 import ROOT,rows

OUT=ROOT/'交付包'
def put(name,text):
    p=OUT/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(text.strip()+'\n',encoding='utf-8')
def table(mapping):return '\n'.join(f'| {k} | {v} |' for k,v in mapping.items())
def main():
    s=json.loads((OUT/'release_summary.json').read_text(encoding='utf-8'))
    diagnostic=json.loads((OUT/'challenge_evaluation.json').read_text(encoding='utf-8'))
    baseline=json.loads((ROOT/'data/v2/baseline_reference500_diagnostic.json').read_text(encoding='utf-8'))
    put('README.md',f'''# 环太平洋经济制裁项目 NLP 交付包

本交付包把固定的 **1,800 篇候选新闻全部完成模型标注、语义审校和范围核验**，供算法、软件和界面成员接入。共保留 {s['action_records']} 条文章内政策动作，形成 {s['policy_events']} 个可展示的政策事件期。所有标注状态均为 complete，没有人工待复核队列。正文无法确认的事实保留空值，低证据或历史提及仍在动作表中保存。

## 从这里开始

| 成员 | 先读取 | 接下来做什么 |
|---|---|---|
| 算法 | data/dyad_week_features.csv 和 data/positive_outcomes.csv | 建立按时间滚动的预测实验，处理未标记样本和观测覆盖，输出未来30天风险 |
| 软件 | data/policy_events.jsonl 和 data/article_texts.jsonl | 导入事件与正文，通过 event_id、action_id、doc_id 关联证据；实现契约中的查询接口 |
| UI | data/ui_bundle.json | 用节点和有向边画图，按国家、时间、阶段和工具筛选，点击查看事件及原文证据 |
| 报告 | docs/NLP技术报告.md | 按模板的引言、相关工作、研究设计、结果分析、结论展望、项目总结整理本人的NLP章节 |

详细规则见 docs/下游接入说明.md、docs/字段字典.md、docs/openapi.json。运行 `python examples/validate_delivery.py` 检查交付文件完整性。示例程序仅使用 Python 标准库；读取交付数据不需要调用外部模型。

## 必须保留的数据含义

- 国家对有方向。实体级制裁映射到实体所属国时，target_scope=entity_country；这不代表全国受到同样限制。
- new_or_upgrade、preparation、relief 分别表示新增或升级、准备信号、缓和变化。历史提及不进入新事件图。
- policy_date 是正文支持的政策宣布日；available_date / first_available_date 是研究中首次可用时间；未来生效日单独保存。
- 缺少制裁事件的国家周是 unlabeled。label_next30d 只有 1 或空值，未生成假负例 0。
- 数据是现有 CAMEO 候选池的1,800篇样本，不能代表全量新闻，也不能直接估计全部环太平洋国家的制裁发生率。
- 标注由大模型完成；证据逐字定位与强模型审校已完成，尚无独立人工金标准的真实准确率。confidence_grade 是等级，不能显示成预测概率。

交付版本 1.0，2026年11月5日冻结。原始新闻未改写。manifest.json 提供文件哈希。
''')
    put('docs/下游接入说明.md','''# NLP 成果接入说明

## 算法成员

读取 dyad_week_features.csv。每行是施加方、目标方和 as_of_date 的组合。as_of_date 定义为该 UTC 日期结束时，7、30、90天窗口均为左开右闭，特征只使用 available_date 不晚于该日的文章。

先按 time_split 划分训练、验证、历史测试和2026最新期诊断。训练和评估目标还要筛选 split_safe_for_evaluation=true，清除30天标签窗口越过分段边界的样本。调参和拟合词典、标准化参数均只能用训练段。相同政策的重复报道应通过 event_id 或事件组隔离，避免同一事件跨训练和验证形成近重复泄漏。2026 是历史数据的最新期诊断，不是本项目部署后取得的前瞻验证。

positive_outcomes.csv 只列出正文支持的新增或升级动作，threat、relief 不作为主任务正例。strict_outcome_eligible=true 的记录具有明确政策日期且通过版本时间检查。first_report_proxy 表示仅有报道日期代理，应单独开展敏感性分析。

label_next30d=1 表示 t 之后30天有符合严格口径的已知正例；空值表示未知或窗口右截断，绝不能直接补为0。当前候选抽样与新闻抓取缺失使“没有发现事件”不能推出“没有发生事件”。可先研究正例与未标记学习，或向上游补充具有可说明观测覆盖的完整事件面板后建立监督分类。现有数据不支持声称已完成全体国家周的校准风险预测。

先交付一个可复现时间回测和一张预测结果表：imposer_country_iso3、target_country_iso3、as_of_date、horizon_days=30、risk_next30d、model_version、calibration_version、coverage_note。风险值须来自下游模型及校准实验，不能拿NLP置信度或新闻数量代替。新闻证据只解释已经观测到的信号，不构成预测因果证明。

## 软件成员

1. 导入 articles.jsonl 和 article_texts.jsonl，以 doc_id 连接；保留原始UTF-8正文。
2. 导入 policy_actions.jsonl，以 action_id 为键；每项动作保留正文引用和所属事件。
3. 导入 policy_events.jsonl，以 event_id 为键；连接节点、原文和动作。
4. graph_nodes.csv 是经济体代码表；upstream_covered 表示上游以该国检索交付过数据，不表示观测完整。
5. graph_edges.csv 的数组字段是JSON字符串，导入数据库时解析；优先直接使用JSONL以免混淆空值。
6. 参考 openapi.json 实现图查询、事件列表、事件详情和文章详情四类接口；该契约是接入设计，不代表服务器已部署。

所有ID在本次冻结数据中稳定；重新抽取并重排动作后可能产生新action_id，新的发布版本须重新核对事件映射。没有目标国家、工具未说明、低证据、条件或否定、历史背景等动作仍在 policy_actions 中，不进入默认事件图；具体原因见 graph_exclusion_reasons。没有被展示不等于原文被删除。

## UI成员

第一版只需要三种相互联动的视图：国家有向图、事件时间线、事件及证据详情。默认显示本次实际提取出事件的节点；无数据的经济体不要画成“风险为零”。箭头由 source 指向 target。通过时间、国家、measure_types 和 phase 筛选，不需要增加与任务无关的聊天或情绪打分功能。

点边后显示：施加方、直接目标、目标范围、工具、阶段、政策日期、首次可用日期、产品、来源链接和原文高亮。实体级边必须显示“针对企业或个人，按所属国汇总”。政策日期未知时显示“未明确”，报道日期代理应标明“首次报道代理”。历史提及只在背景详情中显示，避免与新增事件混计。

证据 start/end 为 Python Unicode码点下标，start_utf16/end_utf16 为 JavaScript字符串下标；均从0开始、左闭右开。前端 `.slice(start_utf16,end_utf16)` 才能正确处理正文中含emoji等非BMP字符的情况。引文详情使用事件中的 evidence 数组，正文取 article_texts 对应doc_id。display_text 对明确的ROT47编码块做等长解码，text保留原文；均按纯文本显示，不能直接作为HTML执行。时间质量不通过的事件可作资料浏览，默认回测与时间趋势应过滤 temporal_eligible=false。

当前 ui_bundle.risk_predictions 为空。下游模型接入后，才增加风险值和模型版本；没有预测时显示“尚无模型预测”，不得补0。NLP confidence_grade 仅以高、中、低证据等级展示。

## 建议的接入顺序

先用 examples/read_delivery.py 读通ID关联和证据，再按openapi实现查询，随后接图和时间线，最后接算法预测表。接入验收以真实文件为准：能从一条边找到原文，目标范围不丢失，时间筛选使用可用时间，空预测不显示成零。
''')
    put('docs/字段字典.md','''# 数据字段与统计口径

| 文件 | 一行代表什么 | 主键与用途 |
|---|---|---|
| annotations_1800.jsonl | 一篇新闻的最终模型标注 | doc_id；article_labels、actions、模型来源 |
| articles.jsonl / articles.csv | 一篇新闻的元信息和时间质量 | doc_id；publication_date、available_date、temporal_eligible |
| article_texts.jsonl | 保留的完整正文 | doc_id、text |
| policy_actions.jsonl / csv | 一篇新闻中的一项动作或历史提及 | action_id；可存在同一事实的多篇报道 |
| policy_events.jsonl | 归并后的一次政策阶段事件 | event_id；关联原始动作与证据 |
| graph_nodes.csv | 一个纳入地理口径的经济体 | id；ISO3，与GDELT原始编码分开 |
| graph_edges.csv | 一次可展示事件的有向国家关系 | event_id、source、target，允许同国对多条事件边 |
| positive_outcomes.csv | 一个已知新增或升级事件 | event_id；不是完整正负标签集 |
| dyad_week_features.csv | 一个核心七国有向国家对在某个周时点的已知信号 | imposer_country_iso3、target_country_iso3、as_of_date |
| ui_bundle.json | UI可直接读取的图和事件详情快照 | nodes、edges、event_details、risk_predictions |

## 文章与动作

article_labels 是文章层多标签；同一篇文章可同时报告新动作、威胁与历史背景。actions[] 内才是具体事件的依据，不能把文章标签直接套到每项动作。

imposer_country_iso3 表示施加方；target_country_iso3 只用于直接限制国家或该国进出口的动作；target_entity_country_iso3 是明确的企业、机构或个人所属国。entity_country 的国家边是统计映射，不把实体制裁扩大为国家全面制裁。无法确认的代码保留 null。

measure_types 可多选：trade_restriction贸易限制；tariff关税；financial_or_asset_freeze金融或资产冻结；export_control_or_entity_list出口管制或实体清单；investment投资限制；energy_or_resources能源资源；shipping_or_transport航运运输；other_economic其他经济措施；uncertain工具未说明。industry_or_product 单独描述产品或行业。

announced_date、effective_date、deadline_date 分别表示宣布、生效和期限。只有年月时，具体日期留空，date_precision 保存精度。conditional_or_negated=true 表示条件、假设或否定，不能作为已实现的新增制裁。出口许可证限制本国供应商向外国供货时，target_country可表示明确的外国目的地；它不同于供应商的target_entity_country，不应强行把这种关系改成本国对本国。

evidence 为正文原句，start/end 可以验证 `text[start:end] == quote`。逐字匹配是文本溯源检查，不证明原新闻真实性，也不证明模型对原句的语义理解一定正确。confidence 为模型证据等级，不是统计概率。

## 事件与图

phase 分为 new_or_upgrade、preparation、relief；历史与普通背景保留在动作表。归并要求同施加方、目标国及范围、阶段、状态、工具，目标词集合Jaccard不低于0.8，且所有报道与首篇的可用日期相差不超过14天。采用固定首日窗口，避免不断滚动把数月政策连成一件事；目标、状态不符时分别保留。此方法偏保守，可能保留近重复，不使用跨目标的强行合并。

policy_date 保存一致且明确的宣布日；first_available_date 是在当前研究中首次可使用的报道日期。label_date_basis=first_report_proxy 时仅能作为报道代理日期。strict_outcome_eligible 要求明确政策日和可用版本日期通过检查。源码中所有政策动作仍可追溯。

地理口径纳入太平洋及其边缘海沿岸经济体、太平洋岛屿经济体与列明地区；完整固定代码表在graph_nodes中。本次上游主动覆盖的只有中、美、日、韩、澳、加、墨七国；正文提取出的其他经济体不代表已对该地区建立完整检索覆盖。

## 特征与标签

article_count_Nd 按doc_id计数；各phase_mentions_Nd 是动作提及数，不能称独立政策次数。各tool_mentions_30d 统计工具提及。conditional_or_negated_mentions_30d、low_confidence_mentions_30d 单独保留信号质量。days_since_last_signal 没有既往信号时为空。

label_next30d 只有1和空值。label_observation=positive表示未来30天有严格口径已知正例；unlabeled表示没有已知正例但没有负例证据；right_censored表示完整30天窗口超出数据截止。label_window_end保存窗口末日，split_safe_for_evaluation=false表示该窗口超出数据截止或跨越时间分段边界。coverage字段明确标识候选抽样范围。
''')
    quantitative={label:s[k] for label,k in [('完成标注的新闻','documents'),('含保留动作的新闻','documents_with_actions'),('文章内动作记录','action_records'),('逐字原文证据','verbatim_evidence_quotes'),('归并后的图事件','policy_events'),('新增或升级事件','new_or_upgrade_outcomes'),('满足严格日期口径的新增结果','strict_dated_outcomes'),('有向国家对周特征行','dyad_week_feature_rows'),('不进入严格时间分析的文章','article_temporal_ineligible'),('正文日期行修正的发布日期','explicit_dateline_date_corrections')]}
    put('docs/NLP技术报告.md',f'''# 环太平洋经济制裁新闻的事件抽取与下游数据构建

本文对应课程项目中的NLP模块，按所提供模板组织为引言、相关工作、研究设计、结果分析、结论展望和项目总结。上游交付新闻与GDELT关联，下游负责预测模型、软件和界面；本文描述已经执行并保留文件证据的文本处理工作。

## 1 引言

项目需要预测有向国家对在未来30天是否出现新增或升级的经济制裁。新闻中的sanction、ban、boycott并不总是政府经济限制：教会处罚、体育抵制、消费者自发抵制、国内监管和历史回顾都可能产生误报。只给整篇文章分类也无法表达一篇新闻中多个措施、相反方向的反制及不同政策阶段。

因此，本模块把新闻转为带施加方、直接目标、措施、阶段、时间与原文证据的动作记录，再形成有向事件图和按观测时间可用的国家对特征。目标是支持下游实验与证据查询；预测器本身不属于本次NLP交付。

## 2 相关工作与技术选择

文档级事件抽取面对跨句论元和多事件混合问题。Xu等在IJCAI 2024的研究用schema描述帮助区分事件角色和多个事件，这为本项目明确角色与阶段的结构化设计提供参考[1]。本项目实现的是大模型的schema提示、程序校验和强模型审校，没有复现SEELE网络、训练LoRA或开展该论文的数据集实验。

DeepSeek官方接口支持JSON对象输出和推理强度设置[2]。JSON格式只解决可解析性，无法自动保证国家方向、新旧政策或经济含义正确；本项目在模型输出后增加原文定位和第二模型的语义检查。时间评估中的词表与IDF应只在训练段拟合，使用Pipeline减少特征泄漏[3]。

## 3 研究设计

### 3.1 原始语料与本轮处理范围

现有上游交付有40,022条GDELT事件记录、24,046行文章记录，对应24,037个URL键；其中12,405篇被上游启发式标为完整正文。全体完整正文含528条精确重复，当前1,800篇候选池已无正文完全相同的记录。候选池来自CAMEO 161/162/163相关条目及完整正文，按词汇、阶段等线索分层抽样。CAMEO和上游相关性均不作为真实标签。

本轮全部处理固定的1,800篇候选新闻。七个上游覆盖国家是中国、美国、日本、韩国、澳大利亚、加拿大、墨西哥。地理代码表扩展到太平洋及边缘海沿岸和列明岛屿经济体，实际覆盖范围仍受七国检索和候选抽样限制。2015—2019样本少，不能单独估计早期表现。

### 3.2 标注目标与口径

文章层记录新增政策、准备信号、缓和、历史背景、无关和证据不足；动作层逐项记录主体、目标、工具、阶段、是否新增、三个日期及证据。政府进口禁令、资产冻结、出口管制、惩罚性关税和强制撤资纳入，纯政治表态、自发抵制、商业纠纷和单纯授权框架不自动算具体经济措施。

对实体制裁保留直接目标与实体所属国；对国家进出口限制才填写直接目标国家。报道明确说制裁但未说明工具时可保留工具未说明的动作，默认不放入严格经济工具图和新增正例，防止臆造资产冻结。未知事实用空值或明确的uncertain语义值表达，所有记录的处理状态为complete。

### 3.3 逐步处理流程

1. 固定1,800篇正文与doc_id，保留元数据、来源和哈希，不改写原文。
2. DeepSeek Flash读取全文，按固定JSON字段逐项抽取；每项动作先给出正文原句，再填写论元。
3. 程序检查枚举、字段、日期和逐字证据位置。不匹配时返回具体错误请求模型重写，不用缺省规则补造标签。
4. DeepSeek V4 Pro对1,797篇逐篇审校，包括无关文章；重点检查漏提、经济含义、施加与目标方向、实体范围、历史新旧和宣布生效差别。反复无法通过引文或格式校验的3篇由当前助手阅读全文收尾，分别保留来源记录；其中1篇包含可确定解码的ROT47文本块。
5. 普通文章使用强模型快速审校；最终路由将六项以上动作、低证据等级和uncertain文章分配到更多推理计算。早期试验曾采用较宽的复杂度阈值；实际每篇的reasoning_effort均保留在日志中。
6. 并发执行、逐条落盘、失败重试和断点续跑，避免重复处理已经通过的新闻。服务地址和合法模型名先经官方接口核实。
7. 单独检查每个动作是否真属于对外经济限制，剔除国内监管、普通收费、补贴、私人抵制等范围误报。再对初次抽取有动作而审校判无动作的53篇进行全文分歧复核，避免因文章主要讲财报、市场或外交而丢失明确历史措施；该轮恢复36篇初步动作，随后重新做范围核验。
8. 对最终结果做日期质量检查、目标范围映射和14天固定首日窗口的保守归并，导出动作、事件、图、特征、正例和UI数据。所有被范围核验排除的原动作仍在audit目录保留依据。

### 3.4 时间与证据约束

程序从正文明确日期行修正一部分发布日期占位值，并同时保存原始日期。available_date使用可信发布日期与GDELT首次观测日的较晚者；若新版正文日期晚于旧事件首次观测超过两天，文章不能进入严格时间回测。未来生效日不作为信息首次可用时间，历史报道也不因为重新出现而变成新制裁。

每条证据都有与完整正文严格一致的字符位置。只允许字形和空白差别的原文替换，文字与数字内容须一致；不允许把省略或改写当作原文。UI另给UTF-16位置，避免JavaScript在emoji等字符前后的高亮错位。原文定位解决可追溯性；语义支持和新闻事实真实性仍是另外两个质量问题。

### 3.5 对提速方法的实际取舍

最初尝试TF-IDF和逻辑回归作为低成本代理。为修正早期诊断中全语料拟合词表的问题，重新使用仅训练折拟合词表的Pipeline，并按同标题分组开展辅助交叉验证。针对旧500篇助手标签，分组五折一致率为 {baseline['cv_accuracy']:.1%}，2026年60篇留出的一致率为 {baseline['temporal_holdout_accuracy']:.1%}。这评价的是旧AI标签的一致性，不能叫人工真值准确率，也不足以支持直接自动标注复杂事件。

最终采用的提速方式是“快速模型提出结构化结果、强模型全文审校、困难文档增加推理、程序完成确定性校验”，结合并发、缓存和断点。范围核验和模型分歧复核分别处理误报与漏提，避免把强模型的一次判断当成真值。主动学习和语义近重复聚类可供以后增量标注研究，但本轮没有将其包装成已经验证的性能贡献，也没有因为同标题就传播标签。

实际初次抽取来源为1,795篇Flash、4篇Pro和1篇当前助手收尾；初次审校使用快速模式1,472篇、增加推理325篇、当前助手收尾3篇。另有53篇分歧复核使用更多推理。最多同时运行20个抽取和64个审校请求，已完成记录从检查点复用。由于没有同样数据和质量门槛下的串行对照，本报告不声称具体加速倍数；记录的模型用量也不等于包含失败调用在内的完整账单。

## 4 结果分析

### 4.1 实际产物

| 指标 | 实际数量 |
|---|---:|
{table(quantitative)}

最终各阶段事件数量为 {json.dumps(s['event_phases'],ensure_ascii=False)}。文章级标签是多选，不能相加当成文章总数。动作记录可包含同一政策的多篇报道；事件期采用保守归并，二者计数含义不同。

全部 {s['verbatim_evidence_quotes']} 条交付证据均通过原文字符片段匹配。初次审校阶段改写了 {s['audit_changes'].get('documents_rewritten',0)} 篇初稿，其中文章标签集合改变 {s['audit_changes'].get('article_label_sets_changed',0)} 篇、动作数量改变 {s['audit_changes'].get('action_counts_changed',0)} 篇。后续范围核验共排除 {s['scope_gate_excluded_actions']} 条不符合研究定义的动作。这些是处理改动数量，不能直接当成纠错准确率或正确率提升。

### 4.2 小规模盲读诊断

固定种子20261104，从候选序号500之后、长度小于5500字符的文章中，按2019及以前、2020至2026各年组随机抽3篇，共24篇。当前助手先阅读完整原文并冻结“是否有明确政府经济动作”的参考结果，再比较Flash和审校版。参考包括13篇有动作和11篇无明确动作；包含历史和研究地理范围外的具体动作，因为地理筛选在图构建时实施。

这24篇的初次Flash和审校版一致率均为 {diagnostic['flash']['agreement']:.1%}，最终处理版为 {diagnostic['scope_filtered']['agreement']:.1%}。另以种子20261106按年组抽取16篇长度小于4500字符的不同文章，初次审校版一致率为 {diagnostic['heldout_assistant_review']['audited']['agreement']:.1%}，最终版为 {diagnostic['heldout_assistant_review']['scope_filtered']['agreement']:.1%}。第二组检查发现了财报评论中的漏提问题，之后用于设计分歧复核，因此两组都属于开发诊断，不能称最终独立测试集。逐项记录见challenge_evaluation.json。

上述数值只衡量相对当前助手参考的“有无具体动作”一致性，不评价每项动作全部字段的正确率。样本小、参考也是AI，且诊断参与了方法改进，不能代替独立人工测试或作为全体文章的真实准确率。全部人工金标准Precision/Recall/F1保持未报告。

### 4.3 与下游任务衔接

交付包含 {s['dyad_week_feature_rows']} 行核心七国有向国家对的周特征。特征包含过去7、30、90天的文章数、各阶段动作提及数和30天工具信号；截止日是 {s['feature_observation_cutoff']}。保留 {s['new_or_upgrade_outcomes']} 个已知新增或升级事件，其中 {s['strict_dated_outcomes']} 个满足明确日期与版本检查的严格结果口径。

由于只有候选抽样和不完整网页抓取，未出现正例的国家周只能称未标记，不能补0。label_next30d只输出1或空值，完整未来30天窗口以外的时点另标右截断，跨训练验证分段的标签窗口标记为不可直接用于评估。下游需补完整覆盖面板或研究正例与未标记学习，再开展风险校准。NLP交付不包含已经训练和验证的30天制裁风险模型。

## 5 结论与展望

本模块完成了固定候选池的全文事件抽取、强模型审校、逐字证据定位、实体与国家范围分离、日期版本检查以及下游图和特征交付。实际价值是把新闻中的政策关系变成可查询、可计算并能回到原文的记录。

当前限制主要来自候选覆盖、机器标注和网页版本。独立人工金标准、完整国家周负例覆盖、官方政策公告比对尚不具备，不能用模型自信度替代。后续优先补这些证据，再研究更广候选召回、实体语义归一化和校准预测；不以堆叠更多展示功能代替可靠性改进。

## 6 项目总结与分工

NLP成员交付：完整标注、文章与动作、政策事件、国家有向图、时间特征、正例表、字段字典、查询契约、复现代码和验收脚本。算法成员负责样本观测假设、滚动回测、预测与校准；软件成员负责数据导入和查询；UI成员负责国家图、时间线和证据详情，并在算法提供真实预测后接入风险展示。

技术记录中可以讨论的改进是：从低准确代理转向全文结构化抽取与强模型审校；用有限推理计算优先处理高复杂文档；将证据可追溯、实体范围和时点约束直接写入数据接口。这些已经在程序中执行。独立事实准确率的提升仍需外部金标准验证。

## 参考资料

[1] Xu Z, Wang P, Ke W, et al. Incorporating Schema-Aware Description into Document-Level Event Extraction. IJCAI 2024, 6597–6605. https://doi.org/10.24963/ijcai.2024/729

[2] DeepSeek 官方 Chat Completions API 与 Anthropic API 兼容说明。https://api-docs.deepseek.com/api/create-chat-completion/ ； https://api-docs.deepseek.com/guides/anthropic_api/

[3] scikit-learn 官方文档 Common pitfalls and recommended practices。https://scikit-learn.org/stable/common_pitfalls.html

数据与方案来源：本地《环太平洋经济制裁事件预测研究方案.docx》、课程项目文档模板、上游制裁语料与分析结果中的语料审计统计。本报告调整了原方案的人工作业要求，按用户指示全部采用模型标注；未声称完成双人标注或标注者一致性实验。
''')
    events=rows(OUT/'data/policy_events.jsonl')
    example=next((e for e in events if e['phase']=='new_or_upgrade' and e['strict_outcome_eligible']),events[0] if events else {})
    put('examples/event_detail.json',json.dumps(example,ensure_ascii=False,indent=2))
    put('examples/read_delivery.py','''from pathlib import Path
import json
ROOT=Path(__file__).resolve().parents[1]
def rows(name):return [json.loads(x) for x in (ROOT/'data'/name).read_text(encoding='utf-8').splitlines() if x]
events=rows('policy_events.jsonl')
texts={r['doc_id']:r['text'] for r in rows('article_texts.jsonl')}
print('events',len(events))
if events:
    e=events[0]
    print(e['event_id'],e['source'],'->',e['target'],e['phase'],e['target_scope'])
    ev=e['evidence'][0];q=ev['quotes'][0]
    assert texts[ev['doc_id']][q['start']:q['end']]==q['quote']
    print(q['quote'])
''')
    # Contract only: the downstream software member implements these routes.
    event_schema={'type':'object','required':['event_id','source','target','target_scope','phase','first_available_date'],
        'properties':{'event_id':{'type':'string'},'source':{'type':'string'},'target':{'type':'string'},
            'target_scope':{'enum':['country','entity_country']},'phase':{'enum':['new_or_upgrade','preparation','relief']},
            'policy_date':{'type':['string','null'],'format':'date'},'first_available_date':{'type':'string','format':'date'},
            'measure_types':{'type':'array','items':{'type':'string'}},'evidence':{'type':'array','items':{'type':'object'}}}}
    paths={}
    for path,desc in [('/v1/graph','按国家、时间、工具和阶段查询有向图'),('/v1/events','分页查询事件列表'),('/v1/events/{event_id}','读取事件详情及证据'),('/v1/articles/{doc_id}','读取来源元信息和完整正文')]:
        params=[]
        if '{event_id}' in path:params=[{'name':'event_id','in':'path','required':True,'schema':{'type':'string'}}]
        elif '{doc_id}' in path:params=[{'name':'doc_id','in':'path','required':True,'schema':{'type':'string'}}]
        else:params=[{'name':name,'in':'query','schema':{'type':'string'}} for name in ['source','target','from','to','phase','measure']]
        paths[path]={'get':{'summary':desc,'parameters':params,'responses':{'200':{'description':'成功；无数据返回空数组或空图，不生成风险零值','content':{'application/json':{'schema':{'type':'object'}}}},'404':{'description':'ID不存在'}}}}
    spec={'openapi':'3.1.0','info':{'title':'NLP事件与证据查询契约','version':'1.0.0','description':'待下游软件实现的契约；当前交付为静态文件，尚无在线服务。'},'paths':paths,
        'components':{'schemas':{'PolicyEvent':event_schema,'Prediction':{'type':'object','required':['imposer_country_iso3','target_country_iso3','as_of_date','horizon_days','risk_next30d','model_version'],
            'properties':{'imposer_country_iso3':{'type':'string'},'target_country_iso3':{'type':'string'},'as_of_date':{'type':'string','format':'date'},'horizon_days':{'const':30},'risk_next30d':{'type':['number','null'],'minimum':0,'maximum':1},'model_version':{'type':'string'},'calibration_version':{'type':['string','null']},'coverage_note':{'type':'string'}}}}}}
    components=spec['components']['schemas']
    components['GraphNode']={'type':'object','required':['id','name_zh','name_en','upstream_covered'],
        'properties':{'id':{'type':'string','pattern':'^[A-Z]{3}$'},'name_zh':{'type':'string'},'name_en':{'type':'string'},'upstream_covered':{'type':'boolean'},'has_extracted_event':{'type':'boolean'}}}
    components['EvidenceQuote']={'type':'object','required':['quote','start','end','start_utf16','end_utf16'],
        'properties':{'quote':{'type':'string'},**{k:{'type':'integer','minimum':0} for k in ['start','end','start_utf16','end_utf16']}}}
    components['EvidenceLink']={'type':'object','required':['action_id','doc_id','source_url','quotes'],
        'properties':{'action_id':{'type':'string'},'doc_id':{'type':'string'},'source_url':{'type':'string'},
            'quotes':{'type':'array','items':{'$ref':'#/components/schemas/EvidenceQuote'}}}}
    components['PolicyEvent']['properties']['evidence']={'type':'array','items':{'$ref':'#/components/schemas/EvidenceLink'}}
    components['GraphResponse']={'type':'object','required':['nodes','edges','coverage'],
        'properties':{'nodes':{'type':'array','items':{'$ref':'#/components/schemas/GraphNode'}},'edges':{'type':'array','items':{'$ref':'#/components/schemas/PolicyEvent'}},'coverage':{'type':'object'}}}
    components['EventListResponse']={'type':'object','required':['items','next_cursor','total'],
        'properties':{'items':{'type':'array','items':{'$ref':'#/components/schemas/PolicyEvent'}},'next_cursor':{'type':['string','null']},'total':{'type':'integer','minimum':0}}}
    components['ArticleResponse']={'type':'object','required':['article','text','display_text'],
        'properties':{'article':{'type':'object','required':['doc_id','title','source_url','available_date']},'text':{'type':'string'},'display_text':{'type':'string'}}}
    responses={'/v1/graph':'GraphResponse','/v1/events':'EventListResponse','/v1/events/{event_id}':'PolicyEvent','/v1/articles/{doc_id}':'ArticleResponse'}
    for path,schema_name in responses.items():
        spec['paths'][path]['get']['responses']['200']['content']['application/json']['schema']={'$ref':'#/components/schemas/'+schema_name}
    for path in ['/v1/graph','/v1/events']:
        for param in spec['paths'][path]['get']['parameters']:
            if param['name'] in {'source','target'}:param['schema']['pattern']='^[A-Z]{3}$'
            if param['name'] in {'from','to'}:param.update(description='包含边界，按first_available_date过滤；ISO日期',schema={'type':'string','format':'date'})
            if param['name']=='phase':param['schema']['enum']=['new_or_upgrade','preparation','relief']
        spec['paths'][path]['get']['parameters'].append({'name':'temporal_eligible','in':'query','description':'时间分析默认仅使用时间质量通过的记录；资料浏览可取消该过滤','schema':{'type':'boolean','default':True}})
    spec['paths']['/v1/events']['get']['parameters'] += [
        {'name':'limit','in':'query','schema':{'type':'integer','minimum':1,'maximum':500,'default':50}},
        {'name':'cursor','in':'query','schema':{'type':'string'},'description':'上一页返回的不透明游标；稳定排序为first_available_date,event_id'}]
    put('docs/openapi.json',json.dumps(spec,ensure_ascii=False,indent=2))
    for name in ['batch_extract_v2.py','run_llm_extract.py','assemble_assistant_annotations.py','run_pipeline_v2.py','build_delivery.py','baseline_diagnostic.py','evaluate_release.py','write_handoff_docs.py','reconcile_disagreements.py','scope_gate.py','text_recovery.py','recover_three_articles.py','validate_delivery.py']:
        dest=OUT/'src'/name;dest.parent.mkdir(exist_ok=True);shutil.copy2(ROOT/'src'/name,dest)
    dest=OUT/'schemas';dest.mkdir(exist_ok=True);shutil.copy2(ROOT/'schemas/article_annotation.schema.json',dest/'article_annotation.schema.json')
    (OUT/'examples').mkdir(exist_ok=True)
    shutil.copy2(ROOT/'src/validate_delivery.py',OUT/'examples/validate_delivery.py')
    shutil.copy2(ROOT/'data/v2/baseline_reference500_diagnostic.json',OUT/'audit/baseline_reference500_diagnostic.json')
    put('docs/复现流程.md','''# 复现与版本说明

数据读取与验收只需Python3.10以上标准库。批量模型抽取使用环境变量ANTHROPIC_AUTH_TOKEN或ANTHROPIC_API_KEY中的DeepSeek密钥，访问官方 https://api.deepseek.com；交付包没有密钥。重跑模型会产生调用费用且可能因模型版本更新得到不同语义结果，固定输出与哈希用于本次实验复现。

完整工作区的执行顺序：

```powershell
python NLP处理方案/src/run_pipeline_v2.py --workers 12 --audit-workers 64 --audit-effort adaptive
python NLP处理方案/src/reconcile_disagreements.py
python NLP处理方案/src/scope_gate.py --workers 20
python NLP处理方案/src/baseline_diagnostic.py
python NLP处理方案/src/build_delivery.py
python NLP处理方案/src/evaluate_release.py
python NLP处理方案/src/write_handoff_docs.py
python NLP处理方案/交付包/examples/validate_delivery.py
```

模型阶段自动读取 NLP处理方案/data/candidates_1800.jsonl，Flash和Pro检查点分别写入data/v2/flash_all.jsonl与audited_all.jsonl；再次执行跳过已成功的doc_id，失败项重新执行。reconciled_all保存分歧复核版，scope_filtered_all保存范围核验后的统一版本。最终构建要求1,800篇全部完成才允许发布。原始请求反复失败的3篇单独保留当前助手来源收尾脚本与日志；重跑时不能把该收尾脚本视为通用模型。旧的500篇助手标注和旧分批文件保留为历史，最终结果以交付包annotations_1800为准。

交付src是同版本代码快照。需要从交付包单独重跑时，按源码ROOT规则补入data/candidates_1800.jsonl和模型检查点；候选及日志在完整工作区保留。读取已发布数据不需要重跑模型。baseline_diagnostic另需numpy和scikit-learn；它只用于旧500篇AI参考标签的诊断。

本次JSON模式保证可解析性，程序保证字段和原文位置，Pro负责第二次语义判断；这些检查不是数学意义上对新闻事实和标签准确率的证明。输出保留模型名、提示词哈希、推理模式、用量和日期；模型服务返回的别名可能随服务版本更新，应优先复用冻结输出。
''')
    original=ROOT/'README.md';archive=ROOT/'docs/初始处理流程历史.md'
    if original.exists() and not archive.exists():shutil.copy2(original,archive)
    original.write_text(f'''# 环太平洋经济制裁项目 NLP 模块

本轮固定候选池1,800篇已完成标注、语义审校、范围核验与分歧复核。最终交付保留{s['action_records']}条动作、{s['policy_events']}个图事件和{s['dyad_week_feature_rows']}行周特征。

请从 [交付包说明](交付包/README.md) 开始；技术过程见 [NLP技术报告](交付包/docs/NLP技术报告.md)，下游成员参照 [接入说明](交付包/docs/下游接入说明.md)。最终标注为 `交付包/data/annotations_1800.jsonl`。旧分批文件和早期500篇结果保留为历史，不作为最终交付。

原始资料只读；模型检查点位于data/v2，代码在src。初始人工双标规划归档在docs/初始处理流程历史.md。本轮按用户指示采用模型处理，没有声称完成独立人工金标准。
''',encoding='utf-8')
    manifest=[]
    for p in sorted(OUT.rglob('*')):
        if p.is_file() and p.name!='manifest.json':manifest.append({'path':p.relative_to(OUT).as_posix(),'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()})
    put('manifest.json',json.dumps({'version':'1.0','files':manifest},ensure_ascii=False,indent=2))
    print('handoff docs written')

if __name__=='__main__':main()
