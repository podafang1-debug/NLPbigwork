# 全量补标数据

在原有 1,800 篇标注之外，新增 10,443 篇带可用正文、片段或标题的文档标注。程序用 TF-IDF 和逻辑回归判断文章相关性，用规则抽取政策动作和证据。补标中有 10,123 篇由程序标注，另有 320 篇沿用已经完成的 Flash 标注。生成本次数据包时的外部 API 调用数为 0。

## 恢复数据

下载仓库后，在仓库根目录运行以下命令。脚本只使用 Python 标准库，校验压缩包和恢复后的文件。

```bash
python 02_文本分析/全量补标/restore_supplement.py
```

可以用 `--output <目录>` 指定恢复位置。保留 [数据包](数据包/) 中的全部 ZIP 和清单。统计见 [summary.json](summary.json)。

## 下游读取

| 恢复后的文件 | 内容 |
| --- | --- |
| `candidates_remaining.jsonl` | 10,443 篇补标文档及证据文本，`text` 包含标注时使用的正文、片段或标题。 |
| `程序判别/annotations_supplement.jsonl` | 10,443 篇文档的文章标签、动作及标注来源。 |
| `程序判别/policy_actions_supplement.jsonl` | 7,988 条文章级动作提及，包含动作类型、方向、状态、日期和证据。部分字段可能为空。 |
| `程序判别/source_article_coverage.jsonl` | 24,046 条上游文章记录与证据覆盖状态，其中 10,920 条缺少可用文本。 |
| `程序判别/source_event_coverage.jsonl` | 40,022 条上游事件记录及对齐状态，其中 17,957 条缺少可用文章证据。 |

- 用 `doc_id` 将补标和动作连接到 `candidates_remaining.jsonl`。证据位置按 Python 字符串索引，可用 `text[start:end]` 取回原文。
- 用 `upstream_event_id` 连接上游事件表。`linked_article_action_ids` 表示关联文章中的动作。`compatible_action_ids` 表示其中方向相同、日期相差不超过三天的候选动作。动作 ID 可能引用 [首批交付包](../原始抽取/交付包/README.md) 中的 `policy_actions.jsonl`。
- 补标动作的 `event_id` 为空。用于建图时需按日期、方向、类型和状态筛选，再做跨新闻事件归并。程序动作标为低置信度，覆盖表中的缺失证据应保留为未知。

## 生成代码

[本地判别脚本](../原始抽取/src/classify_remaining_locally.py) 和 [候选准备脚本](../原始抽取/src/prepare_expansion.py) 随仓库发布。重新生成需要原始抓取数据和原工作区的中间输入。直接读取上述冻结结果只需运行恢复命令。
