# 环太平洋经济制裁项目 NLP 交付包

本交付包把固定的 **1,800 篇候选新闻全部完成模型标注、语义审校和范围核验**，供算法、软件和界面成员接入。共保留 2858 条文章内政策动作，形成 420 个可展示的政策事件期。所有标注状态均为 complete，没有人工待复核队列。正文无法确认的事实保留空值，低证据或历史提及仍在动作表中保存。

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
