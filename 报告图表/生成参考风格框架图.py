from pathlib import Path
base=Path(__file__).with_name('生成详细框架图.py').read_text(encoding='utf-8')
exec(base.split("text(1100,68,")[0])
W,H=2500,1710
im=Image.new('RGB',(W,H),'white');d=ImageDraw.Draw(im)
svg=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}"><rect width="100%" height="100%" fill="white"/>']
BLUE='#125d9b';NAVY='#173e6b';PURPLE='#7442a2';ORANGE='#bd5d13'
def stage(y,h,num,labels):
    rect(28,y,2444,h,'#f8fbfe',NAVY,20)
    rect(28,y,205,h,NAVY,NAVY,20)
    text(130,y+48,num,55,'white',True)
    line([(73,y+88),(187,y+88)],'#b7d0e8')
    for i,s in enumerate(labels):text(130,y+(118 if h<200 else 124)+i*(37 if h<200 else 48),s,33 if h<200 else 36,'white',True)
def band(x,y,w,h,s,color=BLUE,fill='#dcecf8',n=30):
    rect(x,y,w,h,fill,fill,10);text(x+w/2,y+h/2,s,n,color,True)
def icon(x,y,kind,color=BLUE):
    if kind=='bars':
        for i,hh in enumerate([23,38,54]):rect(x+i*20,y+58-hh,10,hh,color,color,1)
    elif kind=='search':
        d.ellipse((x+3,y+3,x+43,y+43),outline=color,width=4)
        svg.append(f'<circle cx="{x+23}" cy="{y+23}" r="20" fill="none" stroke="{color}" stroke-width="4"/>')
        line([(x+39,y+39),(x+60,y+60)],color)
    elif kind=='layers':
        for yy in [0,15,30]:line([(x,y+17+yy),(x+30,y+yy),(x+60,y+17+yy),(x+30,y+34+yy),(x,y+17+yy)],color)
    elif kind=='filter':line([(x,y),(x+60,y),(x+37,y+28),(x+37,y+58),(x+23,y+49),(x+23,y+28),(x,y)],color)
    elif kind=='network':
        line([(x+30,y+5),(x+4,y+54),(x+59,y+54),(x+30,y+5)],color)
        for xx,yy in [(30,5),(4,54),(59,54)]:rect(x+xx-7,y+yy-7,14,14,'white',color,7)
    else:
        rect(x+4,y,49,60,'white',color,5)
        for yy in [16,29,42]:line([(x+15,y+yy),(x+43,y+yy)],color)
        if kind=='calendar':line([(x+4,y+18),(x+53,y+18)],color)
def small(x,y,w,h,title,lines,kind='doc',color=BLUE,n=28):
    rect(x,y,w,h,'white',color,13);icon(x+24,y+30,kind,color)
    size=min(34,int((w-112)/len(title)))
    text(x+101,y+45,title,size,INK,True,'lm')
    for i,s in enumerate(lines):text(x+w/2,y+104+i*41,s,n)

text(1250,49,'图1  总体研究框架',65,INK,True)
text(1250,107,'基于GDELT 2.0数据集和大语言模型的环太平洋经济制裁事件预测研究',37,INK,True)
stage(153,249,'01',['数据准备'])
small(267,176,625,151,'GDELT 2.0关联数据',['40,022条事件记录 · 24,046条文章条目'],'doc',n=28)
small(965,176,652,151,'候选筛选与正文整理',['相关性筛选 · 正文获取 · 去重与质量检查'],'filter',n=28)
small(1690,176,752,151,'统一可用证据文档',['12,243篇：完整正文11,877篇，片段及标题366篇'],'layers',n=27)
line([(892,249),(965,249)],BLUE,True);line([(1617,249),(1690,249)],BLUE,True)
band(267,344,2175,40,'核心七国：中国、美国、日本、韩国、澳大利亚、加拿大、墨西哥；上游事件编码不直接作为真实政策标签',n=27)
line([(1245,402),(1245,435)],BLUE,True)
stage(435,394,'02',['政策信息','抽取与','事件构建'])
rect(255,456,1448,344,'#edf5fb',BLUE,14)
small(280,486,326,204,'政策信息抽取',['模型与程序结合','主体 · 目标 · 工具','阶段 · 日期 · 证据'],'doc',n=27)
small(641,486,326,204,'字段与语义核验',['字段一致性检查','范围与阶段核对','保留来源与置信度'],'doc',n=27)
small(1002,486,326,204,'原文证据定位',['逐字匹配 · 字符位置','证据与新闻关联','支持网页原文高亮'],'search',n=27)
small(1363,486,315,204,'跨报道归并',['合并重复报道','核验信息可用时间','保留事件与动作关联'],'layers',n=26)
for x in [606,967,1328]:line([(x,588),(x+35,588)],BLUE,True)
band(280,718,1398,58,'10,849条动作记录  →  743个归并事件（核心七国间599个）',n=36)
rect(1735,456,707,344,'#f5effb',PURPLE,14)
band(1752,468,673,42,'辅助分析（当前未纳入预测特征）',PURPLE,'#e6d8f4',32)
icon(1766,528,'bars',PURPLE)
text(1855,544,'新闻主题分析',33,INK,True,'lm')
text(2085,591,'共同基础：11,852篇合格英文全文',29)
text(2085,634,'TF-IDF整篇 · 语义整篇 · 语义片段',27)
text(2085,670,'语义证据 · BERTopic',27)
line([(1760,697),(2415,697)],'#c9b2de')
text(2085,726,'情感与立场审核：40篇文章 / 40条动作',29,INK,True)
text(2085,767,'结合语境辨别态度主体，用于内容解释与展示',26,PURPLE)
line([(970,829),(970,863)],BLUE,True)

stage(863,520,'03',['时间特征','构建与','预测实验'])
rect(400,885,1765,120,'#edf6fc',BLUE,14)
icon(440,912,'calendar')
text(540,924,'国家对周特征',36,INK,True,'lm')
band(1000,902,1090,45,'42个有向国家对  |  14,784行周特征',n=37)
text(1280,978,'过去7 / 30 / 90天：历史事件、候选新闻量、动作文章数、阶段与工具等文本信号',29)
band(400,1020,1765,42,'时间约束：仅使用观测时点及之前的信息；训练标签窗口先于测试起点；排除未完整结束的窗口',n=26)
line([(1280,1062),(1280,1080),(770,1080),(770,1101)],BLUE,True)
line([(1280,1080),(1855,1080),(1855,1101)],BLUE,True)
def experiment(x,w,title,items,kind):
    rect(x,1101,w,255,'#fffaf5','#d7823a',16)
    band(x+3,1104,w-6,58,title,ORANGE,'#fae5d0',35)
    for i,s in enumerate(items):
        text(x+25,1191+i*36,'•',28,ORANGE,True,'lm');text(x+49,1191+i*36,s,27,INK,False,'lm')
experiment(315,1000,'未来30天事件收录计数预测',[
    '目标：固定语料未来30天首次收录的事件数量',
    '输入：579个核心七国间时间合格事件；新增、准备、缓和三阶段',
    '方法：训练期均值、90天频率、3类泊松模型',
    '比较：3阶段 × 3时期 × 5方法＝45组；评价MAE及时间曲线'],'bars')
experiment(1370,1020,'未来30天已知正例排序',[
    '目标：依据已有信息，对候选国家对进行优先排序',
    '方法：逻辑回归评分；标签为严格正例与未标记观测',
    '预算：按10%向上取整，42个国家对选取前5个',
    '评价：已知正例召回率；未标记观测不等于真实负例'],'doc')

stage(1423,178,'04',['交互展示','证据追溯'])
rect(275,1460,2165,103,'#eaf4fb',BLUE,15)
items=[('network','国家关系图'),('calendar','事件时间线'),('layers','主题与态度分析'),('bars','预测结果'),('search','原文证据查询')]
for i,(kind,label) in enumerate(items):
    x=300+i*425;icon(x+8,1482,kind,('#167f82' if i==2 else BLUE))
    text(x+98,1514,label,32,INK,True,'lm')
    if i<4:line([(x+405,1477),(x+405,1547)],'#a5c2d8')
line([(770,1356),(770,1403),(730,1403),(730,1460)],BLUE,True)
line([(1855,1356),(1855,1403),(1710,1403),(1710,1460)],BLUE,True)
line([(2085,800),(2460,800),(2460,1411),(1300,1411),(1300,1460)],PURPLE,True,True)
text(1250,1579,'统计结果 → 归并事件 → 政策动作 → 新闻原文与证据高亮',27,BLUE)
rect(40,1631,1610,51,'white',BORDER,8)
text(845,1657,'解释边界：语料收录计数与候选排序 ≠ 现实事件发生概率；未收录事件 ≠ 确认无事件',27)
line([(1710,1657),(1790,1657)],BLUE,True);text(1810,1657,'预测主流程',27,INK,False,'lm')
line([(2040,1657),(2120,1657)],PURPLE,True,True);text(2140,1657,'辅助分析展示',27,INK,False,'lm')
svg.append('</svg>')
im.save(OUT/'图1_总体研究框架图_参考风格.png',dpi=(300,300))
(OUT/'图1_总体研究框架图_参考风格.svg').write_text('\n'.join(svg),encoding='utf-8')
im.resize((1500,1026),Image.Resampling.LANCZOS).save(OUT/'图1_参考风格_预览.png')
print('Created reference-style PNG and SVG')
