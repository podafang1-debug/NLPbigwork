from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from html import escape
import math

OUT=Path(__file__).resolve().parent
W,H=2260,2670
im=Image.new('RGB',(W,H),'white');d=ImageDraw.Draw(im)
svg=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}"><rect width="100%" height="100%" fill="white"/>']
INK='#172938';MUTED='#526878';BLUE='#315c7b';TEAL='#247c80';BORDER='#b9cbd6'
def font(n,bold=False):return ImageFont.truetype('C:/Windows/Fonts/msyhbd.ttc' if bold else 'C:/Windows/Fonts/msyh.ttc',n)
def rect(x,y,w,h,fill='white',stroke=BORDER,r=18):
    d.rounded_rectangle((x,y,x+w,y+h),radius=r,fill=fill,outline=stroke,width=2)
    svg.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}" stroke="{stroke}" stroke-width="2"/>')
def text(x,y,s,n=35,fill=INK,bold=False,anchor='mm'):
    d.text((x,y),s,font=font(n,bold),fill=fill,anchor=anchor)
    a='middle' if anchor[0]=='m' else 'start'
    svg.append(f'<text x="{x}" y="{y}" text-anchor="{a}" dominant-baseline="central" font-family="Microsoft YaHei, Noto Sans CJK SC, sans-serif" font-size="{n}" font-weight="{700 if bold else 400}" fill="{fill}">{escape(s)}</text>')
def line(pts,color=BLUE,arrow=False,dashed=False):
    if dashed:
        for (x1,y1),(x2,y2) in zip(pts,pts[1:]):
            length=math.hypot(x2-x1,y2-y1)
            for z in range(0,int(length),22):
                t=z/length;u=min(z+12,length)/length
                d.line((x1+(x2-x1)*t,y1+(y2-y1)*t,x1+(x2-x1)*u,y1+(y2-y1)*u),fill=color,width=4)
    else:d.line(pts,fill=color,width=4)
    svg.append(f'<polyline points="{" ".join(f"{x},{y}" for x,y in pts)}" fill="none" stroke="{color}" stroke-width="4"'+(' stroke-dasharray="12 10"' if dashed else '')+'/>')
    if arrow:
        (x1,y1),(x,y)=pts[-2:];a=math.atan2(y-y1,x-x1);L=18
        ps=[(x,y),(x-L*math.cos(a-.5),y-L*math.sin(a-.5)),(x-L*math.cos(a+.5),y-L*math.sin(a+.5))]
        d.polygon(ps,fill=color);svg.append(f'<polygon points="{" ".join(f"{a},{b}" for a,b in ps)}" fill="{color}"/>')
def card(x,y,w,h,title,lines,color=BLUE,n=34):
    rect(x,y,w,h)
    text(x+28,y+40,title,38,color,True,'lm')
    for i,s in enumerate(lines):text(x+28,y+98+i*51,s,n,INK,False,'lm')
def heading(x,y,num,title,color=BLUE):
    rect(x,y,61,53,color,color,9);text(x+30,y+26,num,31,'white',True)
    text(x+82,y+27,title,43,INK,True,'lm')

text(1100,68,'经济制裁新闻分析与事件预测研究框架',54,INK,True)
text(1100,128,'GDELT关联新闻 → 政策信息与内容分析 → 时间预测 → 交互展示',33,MUTED)

# One unified corpus; there is no processing split by the early batch size.
rect(100,190,2000,410,'#f2f6f9')
heading(135,215,'01','数据准备与统一语料构建')
card(140,293,925,133,'候选信息获取',['40,022条GDELT事件记录 · 24,046条文章条目'],n=32)
card(1135,293,925,133,'文本整理与覆盖核对',['正文获取、去重、编码检查、来源与缺失状态记录'],n=31)
line([(1065,359),(1135,359)],arrow=True)
rect(290,466,1620,99,'#e4eef4',BLUE)
text(1100,495,'统一可用证据文档  12,243篇',41,BLUE,True)
text(1100,540,'完整正文11,877篇  /  正文片段303篇  /  仅标题63篇',33,MUTED)
line([(1597,426),(1597,446),(1100,446),(1100,466)],arrow=True)
line([(1100,600),(1100,625),(725,625),(725,660)],arrow=True)
line([(1100,625),(1755,625),(1755,660)],TEAL,True)

rect(100,660,1250,703,'#f2f6f9')
heading(135,685,'02','政策信息抽取与事件构建')
card(140,765,1170,167,'政策动作抽取',[
    '结合大语言模型与程序处理，统一字段并保留处理来源',
    '施加方 · 直接目标 · 所属国 · 政策工具 · 阶段 · 日期'],n=33)
line([(725,932),(725,965)],arrow=True)
card(140,965,1170,148,'证据与质量校验',[
    '字段一致性、原文引文与字符位置核验；保留置信度与未知状态'],n=32)
line([(725,1113),(725,1146)],arrow=True)
card(140,1146,1170,170,'跨报道归并与时间约束',[
    '范围及阶段核验 → 重复动作归并 → 信息可用时间检查',
    '10,849条动作记录 → 743个归并事件（核心七国间599个）'],n=32)

rect(1410,660,690,703,'#f0f7f6',stroke='#a9c8c6')
heading(1445,685,'02','辅助内容分析',TEAL)
card(1450,765,610,295,'新闻主题分析',[
    '共同基础：11,852篇合格英文全文',
    'TF-IDF整篇 / 语义整篇',
    '语义片段 / 语义证据 / BERTopic',
    '输出：主题关键词与文章归属'],TEAL,n=31)
card(1450,1094,610,222,'情感与立场案例审核',[
    '情感：40篇文章；立场：40条动作',
    '结合语境区分情绪、态度与观点来源',
    '自动结果与正式审核结果分别保留'],TEAL,n=29)

line([(725,1363),(725,1402),(1100,1402),(1100,1440)],arrow=True)
# Auxiliary analyses go to display, not into the prediction inputs.
line([(1755,1363),(1755,1398),(2170,1398),(2170,2390),(2100,2390)],TEAL,True,True)

rect(100,1440,2000,765,'#f2f6f9')
heading(135,1465,'03','国家对周特征与时间预测')
card(140,1545,1920,214,'按信息可用时间构建周特征',[
    '核心七国 → 42个有向国家对 → 14,784行国家对周观测',
    '历史事件 · 候选新闻量 · 含动作文章数 · 阶段 / 工具 / 条件与不确定性信号'],n=34)
text(1100,1735,'约束：仅使用观测时点及之前的信息，排除未完整结束的标签窗口',29,MUTED)
line([(1100,1759),(1100,1775),(602,1775),(602,1790)],arrow=True)
line([(1100,1775),(1598,1775),(1598,1790)],arrow=True)
card(140,1790,925,321,'未来30天语料收录事件计数',[
    '范围：579个时间合格事件；分新增、准备、缓和阶段',
    '比较：训练期均值、90天频率及3种泊松模型',
    '设计：3个阶段 × 3个时期 × 5种方法 = 45组',
    '评价：MAE、非零观测误差与时间曲线'],n=30)
card(1135,1790,925,321,'未来30天已知正例排序',[
    '标签：严格新增或升级正例 / 未标记观测',
    '方法：逻辑回归评分，按周排列候选国家对',
    '预算：42个国家对时选取前5个（10%向上取整）',
    '评价：预算范围内的已知正例召回率'],n=30)
text(1100,2158,'按时间划分验证期、历史测试期与最新时期诊断，检查特征及标签的时间边界',32,MUTED)
line([(1100,2205),(1100,2270)],arrow=True)

rect(100,2270,2000,245,'#f2f6f9')
heading(135,2295,'04','交互展示与原文证据查询')
text(1100,2391,'国家关系图  ·  事件时间线  ·  计数与排序结果  ·  主题和态度分析',36,INK)
text(1100,2450,'统计结果 → 事件 → 政策动作 → 新闻原文与证据高亮',35,BLUE,True)
text(1100,2556,'虚线表示辅助分析用于解释与展示，主题、情感和立场当前未纳入预测特征',30,TEAL)
text(1100,2605,'结果反映当前语料的收录计数与已知正例排序，不解释为现实事件发生概率',30,MUTED)
svg.append('</svg>')
im.save(OUT/'图1_总体研究框架图_详细版.png',dpi=(300,300))
(OUT/'图1_总体研究框架图_详细版.svg').write_text('\n'.join(svg),encoding='utf-8')
preview=im.copy();preview.thumbnail((1100,1400));preview.save(OUT/'图1_总体研究框架图_预览.png')
print('Saved PNG and SVG')
