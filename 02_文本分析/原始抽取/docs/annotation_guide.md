# 文章与政策动作标注规范 v1

## 目标

在文章中识别是否出现与政府、地区组织或有政策执行权主体有关的经济限制措施，并把每项动作、阶段、时间和原文证据分开记录。标注只依据当前显示的新闻正文和元数据；不能凭常识补出目标、政策动机或日期。

一篇文章可包含多项动作，也可同时回顾旧措施并报道一项新变化。遇到证据不足时标 `uncertain`，不要强行猜测。

## 文章层标签

`article_labels` 可多选：

- `new_policy_action`：正式宣布、已实施或实质扩大新的经济限制。
- `threat_or_preparation`：威胁、提议、法案/审议、调查或谈判等尚未正式宣布的前置信号。
- `relief_or_reversal`：豁免、延期、暂停、缩小范围、解除或撤回。
- `historical_only`：仅回顾已发生政策，没有新的动作或阶段变化。
- `unrelated`：只是含相关词、国内监管禁令、一般商业限制或与研究范围无关的国家/主体。
- `uncertain`：正文不足、互相矛盾或无法可靠判断。

多标签允许。例如文章主要回顾旧限制，同时报道新的正式威胁，可标 `historical_only` 与 `threat_or_preparation`，并分别记录动作。

## 一项政策动作的字段

每个 `actions[]` 元素记录一个政策动作或明确的信号：

- `action_type`：`impose_or_announce`、`threaten`、`propose_or_review`、`investigate`、`expand_or_extend`、`modify_or_delay`、`ease_or_exempt`、`suspend_or_remove`、`historical_reference`、`other`、`uncertain`。
- `status`：`threatened`、`proposed`、`under_review`、`investigated`、`announced`、`implemented`、`expanded`、`extended`、`modified`、`delayed`、`exempted`、`suspended`、`removed`、`withdrawn`、`historical`、`uncertain`。
- `imposer`：采取、计划采取或威胁采取措施的国家/机构。注明文本说话者与政策主体不同的情况。
- `imposer_country_iso3`：正文可确认的施加方国家 ISO 3166-1 alpha-3 代码；无法确认填 `null`。机构主体单独保留在 `imposer`。
- `target_entity`、`target_entity_type`：直接受限目标及目标类型。
- `target_country` 与 `target_country_iso3`：政策明确针对的国家及其 ISO 3166-1 alpha-3 代码。只限制某企业时不要把其归属国填成国家级目标。
- `target_entity_country_iso3`：目标为企业/机构时，正文明确指出的实体所属国代码；不能仅凭公司名称或常识推断。它支持把实体级动作映射到国家对，但输出仍标明目标是实体，不代表国家整体受限。
- `measure_types`：`trade_restriction`、`tariff`、`financial_or_asset_freeze`、`export_control_or_entity_list`、`investment`、`energy_or_resources`、`shipping_or_transport`、`other_economic`、`uncertain`。多项可选。
- `industry_or_product`：只抽取正文明确提及的产业、产品或商品。措施类型与产业范围是两类字段。
- `is_new_or_upgrade`：`yes`、`no`、`uncertain`。只有相对于此前措施存在明确的新动作/范围扩展才标 `yes`。
- `announced_date`、`effective_date`、`deadline_date`：ISO 日期；找不到不推断。原文只有月/年时用 `date_precision` 表示精度，字段留空。
- `speaker`、`attribution`：发言者/消息来源及 `official`、`named_report`、`anonymous_report`、`analyst_opinion`、`media_narration`、`unclear`。
- `conditional_or_negated`：是否条件性、否定或官方否认。
- `response_to_action_ids`：只有报道明确建立回应关系时才填写；时间先后或互相提及不足以证明因果。
- `evidence[]`：支持该动作判断的原文短句。每项动作至少一条证据；无证据不作确定标注。人工标注只需逐字复制短句，处理脚本会在正文中定位并补齐字符起止位置；无法匹配的证据进入复核队列。
- `confidence`：`high`、`medium`、`low`；这是标注员的判断等级，不等于经过校准的统计概率。

## 经济限制口径

核心措施：贸易禁令、进口/出口限制、资产冻结、金融与支付限制、禁运，以及有明确经济约束内容的实体/企业制裁。

分别记录并可作为扩展口径分析：出口管制、实体清单、明确的惩罚性关税、投资限制、能源资源限制、航运限制。

仅出现 `ban`、`sanction`、`tariff` 或 CAMEO 161/162/163 不能判定为正例。需确认政策主体、目标以及经济约束的实际内容。普通贸易救济、国内行政禁令、外交谴责、自发消费者抵制、旧制裁报道本身不是新增政策。

经济援助暂停只有在正文明确是政府对外政策限制时才按扩展口径记录。外交关系变化作为背景事件，不自动算经济制裁。

## 事件去重原则

先按文章逐项标出动作，之后按方案将事件期候选窗口设为 14 天：同一施加方、目标方和措施工具一致，相关报道间隔不超过 14 天，且政策状态没有实质变化时，归并为同一政策事件期。窗口以候选事件的首篇报道日期计算，不采用连续滚动窗口，避免长时间链式合并。

14 天只是候选归并规则，不等于事实确认。目标、措施类型或政策文件明显不同，或文章只是泛泛回顾旧政策时，应拆为不同事件/历史提及；如果措施进入实施、扩大、暂停等不同实质阶段，应分别保留阶段记录，并人工判断是否为同一政策的更新。缺少主体、目标或措施类型时交由人工裁决。输出保留原文章、动作、日期、归并依据和复核状态，不能因归并丢失单篇证据。

如果正文仅说明某措施“是对另一措施的回应”，才记录回应关系；不得把时间相邻写成因果。

## 标注与裁决

每篇试标文章由两人独立标注，汇总分歧后修订规范。冻结规范后主金标准 800 篇仍由两人独立标注，第三人裁决分歧。保留三份原始标注、裁决版和规范版本；报告文章层多标签一致性、动作字段一致性与分类/方向/阶段指标。

标注员不查看 CAMEO 代码、关键词命中数、相关性级别及模型抽取结果。正文缺失、严重拼接和当前首页替换旧文等先标质量风险，不把它们归为普通负例。
