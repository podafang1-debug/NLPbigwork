from docx import Document
from docx.shared import Cm, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_BREAK
from pathlib import Path

OUT = Path(r"E:\学习内容\自然语言处理\大作业\环太平洋经济制裁事件预测研究方案.docx")

NAVY = "1F4E79"
BLUE = "D9EAF7"
PALE = "F5F8FB"
GRID = "D9D9D9"
TEXT = "1F1F1F"


def set_cell_shading(cell, fill):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_border(cell, color=GRID, sz="6"):
    tc_pr = cell._tc.get_or_add_tcPr()
    borders = tc_pr.first_child_found_in("w:tcBorders")
    if borders is None:
        borders = OxmlElement("w:tcBorders")
        tc_pr.append(borders)
    for edge in ("top", "left", "bottom", "right"):
        tag = qn(f"w:{edge}")
        element = borders.find(tag)
        if element is None:
            element = OxmlElement(f"w:{edge}")
            borders.append(element)
        element.set(qn("w:val"), "single")
        element.set(qn("w:sz"), sz)
        element.set(qn("w:space"), "0")
        element.set(qn("w:color"), color)


def set_cell_margins(cell, top=100, start=110, bottom=100, end=110):
    tc = cell._tc
    tc_pr = tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for m, v in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{m}"))
        if node is None:
            node = OxmlElement(f"w:{m}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(v))
        node.set(qn("w:type"), "dxa")


def set_repeat_table_header(row):
    tr_pr = row._tr.get_or_add_trPr()
    tbl_header = OxmlElement("w:tblHeader")
    tbl_header.set(qn("w:val"), "true")
    tr_pr.append(tbl_header)


def set_font(run, name="Microsoft YaHei", size=10.5, bold=False, color=TEXT):
    run.font.name = name
    run._element.rPr.rFonts.set(qn("w:eastAsia"), name)
    run._element.rPr.rFonts.set(qn("w:ascii"), name)
    run._element.rPr.rFonts.set(qn("w:hAnsi"), name)
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = RGBColor.from_string(color)


def set_paragraph_format(p, before=0, after=6, line=1.35, first_indent=0):
    pf = p.paragraph_format
    pf.space_before = Pt(before)
    pf.space_after = Pt(after)
    pf.line_spacing = line
    if first_indent:
        pf.first_line_indent = Cm(first_indent)


def add_para(doc, text="", style=None, bold_lead=None, before=0, after=6, indent=True):
    p = doc.add_paragraph(style=style)
    set_paragraph_format(p, before=before, after=after, first_indent=0.74 if indent and style is None else 0)
    if bold_lead and text.startswith(bold_lead):
        a = p.add_run(bold_lead)
        set_font(a, bold=True)
        b = p.add_run(text[len(bold_lead):])
        set_font(b)
    else:
        r = p.add_run(text)
        set_font(r)
    return p


def add_bullet(doc, text, level=0):
    p = doc.add_paragraph(style="List Bullet" if level == 0 else "List Bullet 2")
    set_paragraph_format(p, after=3, line=1.25)
    r = p.add_run(text)
    set_font(r)
    return p


def add_heading(doc, text, level=1):
    p = doc.add_paragraph(style=f"Heading {level}")
    set_paragraph_format(p, before=15 if level == 1 else 10, after=6, line=1.15)
    r = p.add_run(text)
    set_font(r, size=15 if level == 1 else 12, bold=True, color="000000")
    return p


def add_table(doc, headers, rows, widths=None, font_size=9.2):
    table = doc.add_table(rows=1, cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.style = "Table Grid"
    table.autofit = False
    hdr = table.rows[0]
    set_repeat_table_header(hdr)
    for idx, h in enumerate(headers):
        cell = hdr.cells[idx]
        cell.width = Cm(widths[idx]) if widths else cell.width
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        set_cell_shading(cell, NAVY)
        set_cell_border(cell)
        set_cell_margins(cell)
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        set_paragraph_format(p, after=0, line=1.15)
        r = p.add_run(h)
        set_font(r, size=font_size, bold=True, color="FFFFFF")
    for r_idx, row in enumerate(rows):
        cells = table.add_row().cells
        for idx, val in enumerate(row):
            cell = cells[idx]
            cell.width = Cm(widths[idx]) if widths else cell.width
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            set_cell_border(cell)
            set_cell_margins(cell)
            if r_idx % 2 == 1:
                set_cell_shading(cell, PALE)
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER if idx == 0 and len(str(val)) < 12 else WD_ALIGN_PARAGRAPH.LEFT
            set_paragraph_format(p, after=0, line=1.18)
            run = p.add_run(str(val))
            set_font(run, size=font_size)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)
    return table


def add_numbered(doc, items):
    for item in items:
        p = doc.add_paragraph(style="List Number")
        set_paragraph_format(p, after=3, line=1.25)
        r = p.add_run(item)
        set_font(r)


def add_page_number(paragraph):
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = paragraph.add_run("第 ")
    set_font(run, size=8.5, color="666666")
    fld_char1 = OxmlElement("w:fldChar")
    fld_char1.set(qn("w:fldCharType"), "begin")
    instr_text = OxmlElement("w:instrText")
    instr_text.set(qn("xml:space"), "preserve")
    instr_text.text = "PAGE"
    fld_char2 = OxmlElement("w:fldChar")
    fld_char2.set(qn("w:fldCharType"), "end")
    run._r.append(fld_char1)
    run._r.append(instr_text)
    run._r.append(fld_char2)
    run2 = paragraph.add_run(" 页")
    set_font(run2, size=8.5, color="666666")


doc = Document()
section = doc.sections[0]
section.top_margin = Cm(2.3)
section.bottom_margin = Cm(2.1)
section.left_margin = Cm(2.35)
section.right_margin = Cm(2.35)

styles = doc.styles
styles["Normal"].font.name = "Microsoft YaHei"
styles["Normal"]._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
styles["Normal"].font.size = Pt(10.5)
for s in ("Title", "Subtitle", "Heading 1", "Heading 2", "Heading 3"):
    styles[s].font.name = "Microsoft YaHei"
    styles[s]._element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")

# Title page
p = doc.add_paragraph(style="Title")
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
set_paragraph_format(p, before=76, after=12, line=1.2)
r = p.add_run("环太平洋经济制裁事件预测研究方案")
set_font(r, size=22, bold=True, color="000000")

p = doc.add_paragraph(style="Subtitle")
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
set_paragraph_format(p, after=24, line=1.25)
r = p.add_run("基于 GDELT 二点零数据集和大语言模型")
set_font(r, size=13, color="000000")

intro = doc.add_paragraph()
intro.alignment = WD_ALIGN_PARAGRAPH.CENTER
set_paragraph_format(intro, before=12, after=18, line=1.45)
r = intro.add_run("自然语言处理课程大作业研究设计\n三人小组  二十天冲刺实施计划")
set_font(r, size=11.5, color="555555")

p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
set_paragraph_format(p, before=70, after=0)
r = p.add_run("2026 年 10 月")
set_font(r, size=10.5, color="555555")

doc.add_page_break()

# 1
add_heading(doc, "一 方案概述")
add_para(doc, "本方案围绕环太平洋经济体之间的经济制裁事件构建短期预测框架。研究将 GDELT 二点零提供的全球新闻事件流、新闻传播轨迹和语义元数据，结合大语言模型对候选新闻的结构化识别，用于预测未来三十天内是否会发生新增或升级的经济制裁。")
add_para(doc, "项目目标不是简单统计新闻中是否出现制裁词汇，而是建立一条可复查的证据链：先识别候选新闻，再判定其是否属于经济制裁、由谁施加、针对谁、采用何种工具，并将历史信号转化为可预测的国家对时序样本。")
add_heading(doc, "二 研究任务与边界")
add_heading(doc, "二点一 核心预测任务", 2)
add_para(doc, "以施加方 i、目标方 j 和预测时点 t 构成一个样本。模型仅使用 t 时点及以前的观测信息，判断 i 在其后的三十天内是否会针对 j 实施新的或升级的经济制裁。预测按周滚动进行，以缓解逐日样本极度稀疏的问题。")
add_table(doc, ["任务", "定义", "作用"], [
    ["主任务", "未来三十天是否发生新增或升级制裁", "衡量短期预警能力"],
    ["辅助任务一", "未来是否出现公开制裁威胁", "识别前置信号"],
    ["辅助任务二", "未来是否出现制裁解除或缓和", "刻画政策反向变化"],
    ["辅助任务三", "制裁工具类型识别", "贸易 金融 技术 投资 能源 航运等"],
], widths=[3.0, 7.4, 5.4])
add_heading(doc, "二点二 地理范围与分析单位", 2)
add_para(doc, "环太平洋范围采用固定的可复现地理规则：纳入拥有太平洋海岸线或位于太平洋岛屿区域，且能够在 GDELT 行动者编码中稳定识别的经济体。项目将建立完整代码表并写入附录，不以便利性为由只挑选少数国家。")
add_para(doc, "分析单位是有方向的国家对。例如，美国对中国实施限制与中国对美国采取反制是两条不同的关系序列。研究仅保留施加方和目标方均属于环太平洋范围的样本。")
add_heading(doc, "二点三 制裁事件定义", 2)
add_para(doc, "经济制裁事件指政府、地区组织或具有政策执行权的主体，针对另一经济体、组织、企业、行业或个人实施、宣布、升级、延长、调整、暂停或解除具有明确经济约束力的措施。")
add_table(doc, ["纳入情形", "排除情形"], [
    ["贸易禁令 进口出口限制 关税性惩罚", "纯外交谴责或无经济约束的政治表态"],
    ["金融制裁 资产冻结 支付限制", "普通贸易谈判与市场波动"],
    ["技术出口管制 实体清单 投资限制", "企业商业纠纷或一般合同争议"],
    ["能源 航运 关键资源相关限制", "仅回顾旧制裁且未出现政策变化的新闻"],
], widths=[8.0, 7.8])

# 3
add_heading(doc, "三 数据来源与数据集构建")
add_para(doc, "GDELT 二点零的核心价值在于提供覆盖全球新闻的结构化事件流与高频更新记录。其 Events、EventMentions 与 GKG 三类数据具有互补关系。GDELT 不直接提供完整新闻正文，因此 LLM 的文本输入将以候选新闻的标题、摘要或可归档上下文为主，并保留来源链接和抓取时间。")
add_table(doc, ["数据层", "主要字段或内容", "研究用途"], [
    ["Events", "行动者 目标 事件码 日期 地理 情绪 报道量", "构建双边关系和冲突信号"],
    ["EventMentions", "事件的报道时间 来源 提及轨迹", "计算媒体扩散与关注度"],
    ["GKG", "主题 人物 组织 地点 语气 文档链接", "提供新闻语义和实体线索"],
    ["LLM 输出", "制裁状态 方向 工具 阶段 置信度", "形成高层政策语义特征"],
    ["人工金标准", "双人独立标注与裁决结果", "验证标签与测试集可信度"],
], widths=[2.7, 7.8, 5.3])
add_heading(doc, "三点一 数据处理规则", 2)
add_numbered(doc, [
    "建立 CAMEO 行动者代码、FIPS 地理代码与 ISO 展示代码之间的唯一映射表。",
    "统一日期、时区与预测截止时间，保证每个特征只包含预测时点之前的信息。",
    "清除无有效施加方或目标方的记录，并处理同一事件的多媒体重复报道。",
    "分别保存原始层、清洗层、样本层和特征层数据，并为每个版本记录提取日期和生成规则。",
])
add_heading(doc, "三点二 时间划分", 2)
add_table(doc, ["用途", "建议时间范围", "使用原则"], [
    ["训练集", "2015 年至 2022 年", "用于模型学习和特征构建"],
    ["验证集", "2023 年", "用于提示词和模型选择"],
    ["测试集", "2024 年至 2025 年", "完全隔离 用于最终评估"],
    ["前瞻性验证", "2026 年可获得的完整月份", "模拟实际应用条件"],
], widths=[3.1, 5.8, 6.9])
add_para(doc, "所有实验均采用时间切分和滚动回测。随机打乱训练集与测试集会把未来新闻信息混入历史样本，造成不真实的高分，因此不得采用。")

# 4
add_heading(doc, "四 制裁标签构建与质量控制")
add_para(doc, "制裁标签不能只依赖关键词，也不能直接将某一个 CAMEO 事件码视为真实政策事实。CAMEO 中的制裁、禁运、抵制、威胁和放松限制相关类别可以作为高价值候选线索，但仍需进行方向、时间和政策含义验证。")
add_heading(doc, "四点一 四层证据链", 2)
add_table(doc, ["层级", "工作内容", "质量目标"], [
    ["一 候选池", "事件码 关键词 GKG 主题和国家对筛选", "优先保证高召回 降低漏检"],
    ["二 LLM 判定", "输出制裁状态 方向 工具 阶段和置信度", "统一格式 可审计 可复跑"],
    ["三 人工标注", "双人独立标注 冲突裁决", "形成金标准并衡量一致性"],
    ["四 事件期合并", "合并重复新闻与连续报道", "避免把一次政策重复计数"],
], widths=[2.7, 8.0, 5.1])
add_heading(doc, "四点二 候选新闻筛选", 2)
add_bullet(doc, "使用制裁、禁运、抵制、威胁、解除等 CAMEO 相关事件类别作为候选入口。")
add_bullet(doc, "同时使用 sanctions、embargo、boycott、export control、tariff、asset freeze、entity list、trade restriction 等中英文词汇与 GKG 主题。")
add_bullet(doc, "要求施加方和目标方可映射至研究范围；无法明确方向的记录进入低置信度待核验队列。")
add_heading(doc, "四点三 LLM 结构化抽取", 2)
add_para(doc, "对候选新闻采用固定提示词和固定 JSON 输出字段。输出包含是否为经济制裁、政策阶段、施加方、目标方、目标类型、制裁工具、是否属于新增或升级、证据等级与置信度。温度设为零，并记录模型版本与提示词版本。")
add_heading(doc, "四点四 人工金标准与事件期合并", 2)
add_para(doc, "三名成员共同完成约八百条样本的双重人工标注。B 负责标注规范和冲突裁决，最终报告标注者一致性、LLM 的 Precision、Recall 和 F1，以及施加方至目标方方向识别准确率。")
add_para(doc, "当施加方、目标方和制裁工具一致，且相关报道间隔不超过十四天、政策状态未发生实质变化时，将其合并为同一个制裁事件期。事件期第一天定义为制裁发生或升级日，之后的重复报道只用于构建传播热度特征。")

# 5
add_heading(doc, "五 特征体系与预测模型")
add_heading(doc, "五点一 特征体系", 2)
add_table(doc, ["特征组", "代表变量"], [
    ["历史制裁轨迹", "过去七 三十 九十天制裁次数 升级频率 距上次制裁时间"],
    ["双边冲突信号", "负面事件数量 Goldstein Scale 均值和波动 敌对事件比例"],
    ["新闻传播信号", "报道篇数 媒体来源数 提及次数 扩散斜率 爆发程度"],
    ["情绪与主题信号", "AvgTone 负面比例 贸易 金融 技术 能源 航运主题强度"],
    ["LLM 政策信号", "威胁 宣布 实施 升级 缓和比例 制裁工具和行业分布"],
    ["关系结构信号", "双向不对称性 互惠制裁 共同目标和区域关系网络"],
], widths=[4.1, 11.7])
add_heading(doc, "五点二 模型比较", 2)
add_table(doc, ["模型组", "代表方法", "目的"], [
    ["朴素基线", "历史频率 最近是否发生制裁", "检验任务是否优于简单惯性规则"],
    ["传统模型", "Logistic Regression Random Forest XGBoost 或 LightGBM", "评估结构化 GDELT 特征"],
    ["时序模型", "GRU LSTM TCN 或 Temporal Transformer", "捕捉持续关系恶化和新闻升温"],
    ["提出模型", "数值时序通道与 LLM 语义通道的门控融合", "检验语义增强的增益"],
], widths=[3.3, 7.3, 5.2])
add_heading(doc, "五点三 消融实验", 2)
add_para(doc, "主模型必须至少完成四类消融：去除 LLM 语义特征、去除新闻传播特征、去除情绪特征、去除历史制裁特征。只有在相同时间切分下比较这些结果，才能说明 LLM 是否真实提升了预测能力。")

# 6
add_heading(doc, "六 实验设计 结果解释与风险控制")
add_heading(doc, "六点一 评价指标", 2)
add_table(doc, ["指标", "解释"], [
    ["PR AUC", "稀有事件任务的核心排序指标"],
    ["Precision Recall F1", "衡量预警准确性与覆盖率"],
    ["Precision at K", "每周仅预警风险最高 K 个国家对时的实用性"],
    ["Brier Score 与校准曲线", "检验风险概率是否可信"],
    ["平均提前量", "衡量正确预警在制裁发生前的平均领先时间"],
], widths=[5.0, 10.8])
add_heading(doc, "六点二 滚动回测", 2)
add_para(doc, "采用逐年扩展训练窗口。例如，用 2015 至 2021 年训练并预测 2022 年，再用 2015 至 2022 年训练并预测 2023 年。每次预测均模拟研究者当时只能观察历史新闻的条件。训练阶段可以进行类别加权或负样本下采样，但测试集必须保留真实分布。")
add_heading(doc, "六点三 案例与误差分析", 2)
add_para(doc, "至少选择两个预测成功案例、一个误报案例和一个漏报案例。每个案例展示历史冲突信号、新闻扩散变化、LLM 识别的政策阶段、模型风险曲线和最终实际结果。错误应区分为突发政策导致的漏报、媒体热议但未落地导致的误报、方向识别错误和时间窗口判断错误。")
add_heading(doc, "六点四 研究限制", 2)
add_bullet(doc, "GDELT 反映的是媒体事件流，不能与真实政策事实完全等同。")
add_bullet(doc, "不同语言和新闻来源的覆盖并不均衡，可能存在媒体报道偏差。")
add_bullet(doc, "突发性政策决定可能缺少可供模型提前识别的新闻信号。")
add_bullet(doc, "LLM 标签存在模型偏差，因此必须用人工金标准和独立测试集控制。")

# 7
add_heading(doc, "七 大语言模型使用与成本控制")
add_para(doc, "本项目不将全部 GDELT 记录发送给商业大模型。大语言模型只处理经事件码、主题、关键词和国家对筛选后的高价值候选新闻，并主要阅读短标题、摘要和结构化元数据。最终预测阶段使用已生成的特征，不重复调用 LLM。")
add_table(doc, ["环节", "成本控制措施"], [
    ["候选筛选", "先用 GDELT 事件码 关键词和主题过滤百万级原始记录"],
    ["文本输入", "只输入标题 摘要和必要元数据 不输入重复全文"],
    ["LLM 调用", "优先处理一千五百至两千条高价值候选记录"],
    ["人工核验", "三人共同完成约八百条双重标注"],
    ["模型运行", "训练和预测阶段使用离线生成的结构化特征"],
], widths=[4.0, 11.8])
add_para(doc, "可根据设备与预算选择本地开源模型或少量商业模型调用。论文中的定位应为“大语言模型辅助的弱监督语义标注与特征增强”，而不是让大模型直接凭常识预测国际政治。")

# 8
add_heading(doc, "八 三人分工")
add_table(doc, ["成员", "主负责方向", "主要工作", "最终交付"], [
    ["A", "数据与事件工程", "GDELT 下载 清洗 代码映射 三表关联 国家对周度面板", "数据集 数据字典 质量报告"],
    ["B", "LLM 与标签体系", "候选事件池 标注手册 LLM 抽取 人工标注组织 标签评估", "金标准集 LLM 标签集 一致性报告"],
    ["C", "预测模型与实验评估", "基线模型 时序模型 融合模型 回测 消融 图表和案例", "模型代码 结果表 可视化 误差分析"],
], widths=[1.3, 3.8, 7.0, 4.0], font_size=8.8)
add_para(doc, "人工标注由三人共同完成，B 负责规范和裁决。论文写作采用主笔加互审方式：A 主写数据构建，B 主写标签与 LLM 方法，C 主写模型和实验；绪论、文献综述、结论、局限性和答辩材料由三人共同完成。")

# 9
add_heading(doc, "九 二十天冲刺计划")
add_table(doc, ["时间", "A 数据与事件工程", "B LLM 与标签体系", "C 模型与评估", "共同产出"], [
    ["第 1 天", "确定字段与数据结构", "起草制裁定义", "确定预测任务与指标", "研究设计书 v1"],
    ["第 2 天", "建立国家代码映射", "编制边界案例", "搭建基线框架", "数据字典 标注手册 v1"],
    ["第 3 至 4 天", "抓取清洗三类数据", "制定候选规则与 JSON 格式", "建立回测代码", "候选池与初版面板"],
    ["第 5 天", "完成国家对日期合并", "组织一百条试标注", "检查标签分布", "标注手册 v2"],
    ["第 6 至 8 天", "输出可标注候选表", "三人双重标注并裁决", "完成特征接口", "八百条金标准集"],
    ["第 9 天", "事件期合并与预测标签", "冻结提示词 运行 LLM", "训练传统基线", "标签集与基线结果"],
    ["第 10 天", "冻结数据与特征规则", "抽检 LLM 标签", "确认时间边界", "冻结报告"],
    ["第 11 至 12 天", "构造滚动特征", "生成语义特征", "训练时序模型", "完整特征与时序结果"],
    ["第 13 至 14 天", "检查缺失与泄漏", "输出标签质量统计", "训练融合模型和消融", "主实验结果"],
    ["第 15 至 16 天", "稳健性检查", "分析边界案例", "完成回测 校准 分组", "最终图表与结论"],
    ["第 17 至 18 天", "撰写数据章节", "撰写标签章节", "撰写模型与结果章节", "论文完整初稿"],
    ["第 19 至 20 天", "检查可复现性", "准备 LLM 问答", "准备模型问答", "定稿 答辩 PPT 模拟答辩"],
], widths=[2.0, 3.8, 3.9, 3.9, 3.0], font_size=7.5)
add_heading(doc, "十 项目检查点与最终交付")
add_table(doc, ["检查点", "必须完成内容", "未完成时的处理"], [
    ["第 5 天结束", "候选池 试标注 标注手册 v2", "修订规则后再进入大规模标注"],
    ["第 10 天结束", "数据 标签 提示词 训练测试划分冻结", "停止新增需求 仅修复明确错误"],
    ["第 16 天结束", "模型 消融 回测 图表全部完成", "后续只做写作 分析和答辩准备"],
], widths=[3.3, 8.2, 5.1])
add_para(doc, "最终提交包应包含研究论文、答辩演示文稿、可复现实验代码、原始与处理后数据说明、国家代码表、标注手册、人工金标准样本、LLM 提示词和实验记录表。")

# sources
add_heading(doc, "参考资料")
add_para(doc, "GDELT Project. Data Querying Analyzing and Downloading. https://gdeltproject.org/data.html", indent=False, after=3)
add_para(doc, "GDELT Project. GDELT Event Database Codebook Version Two. https://data.gdeltproject.org/documentation/GDELT-Event_Codebook-V2.0.pdf", indent=False, after=3)
add_para(doc, "CAMEO. Verb Codebook. https://data.gdeltproject.org/documentation/CAMEO.Manual.1.1b3.pdf", indent=False, after=3)
add_para(doc, "GDELT Project. Complex Queries Combining Events EventMentions and GKG. https://blog.gdeltproject.org/complex-queries-combining-events-eventmentions-and-gkg/", indent=False, after=3)

# Footer page number
footer = section.footer
fp = footer.paragraphs[0]
add_page_number(fp)

doc.core_properties.title = "环太平洋经济制裁事件预测研究方案"
doc.core_properties.subject = "自然语言处理课程大作业研究设计"
doc.core_properties.author = ""
doc.core_properties.comments = ""
doc.save(OUT)
print(OUT)
