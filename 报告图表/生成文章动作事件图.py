from pathlib import Path
base=Path(__file__).with_name('生成参考风格框架图.py').read_text(encoding='utf-8')
exec(base.split("text(1250,49,")[0])
W,H=2500,1970
im=Image.new('RGB',(W,H),'white');d=ImageDraw.Draw(im)
svg=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}"><rect width="100%" height="100%" fill="white"/>']
TEAL='#207d80';PURPLE='#7442a2';ORANGE='#bd5d13'
text(1250,60,'图2  文章、动作与事件转换示意图',62,INK,True)
text(1250,123,'从新闻中的政策提及到跨报道事件归并，并保留证据与时间依据',35,MUTED)
for x,w,num,title,sub in [(55,690,'01','文章层','保留新闻正文与来源信息'),(890,690,'02','动作层','按具体政策行为分别记录'),(1780,665,'03','事件层','跨报道归并，减少重复统计')]:
    rect(x,179,w,109,NAVY,NAVY,15)
    text(x+59,219,num,42,'white',True)
    text(x+121,217,title,39,'white',True,'lm')
    text(x+121,261,sub,27,'#dbe9f5',False,'lm')
def paper(x,y,title,meta,quotes):
    rect(x+13,y+13,650,272,'#e6edf3','#e6edf3',13)
    rect(x,y,650,272,'#fcfdff','#9fbad0',13)
    icon(x+22,y+22,'doc');text(x+104,y+46,title,37,INK,True,'lm')
    text(x+26,y+100,meta,27,MUTED,False,'lm')
    for i,(quote,color,fill) in enumerate(quotes):
        rect(x+25,y+134+i*57,600,46,fill,fill,6)
        text(x+42,y+157+i*57,quote,27,color,False,'lm')
paper(75,330,'文章A  政策综合报道','文档ID A  |  来源、发布日期与正文版本',[
 ('证据①  甲国宣布对乙国采取某项出口限制。',BLUE,'#e1eef8'),
 ('证据②  甲国同时提出另一项进口限制计划。',ORANGE,'#fff0db')])
paper(75,902,'文章B  同一政策的后续报道','文档ID B  |  独立保存报道来源与正文',[
 ('证据③  报道甲国对乙国的同一项出口限制。',BLUE,'#e1eef8')])
band(95,674,610,69,'一篇文章可包含多项政策动作',BLUE,'#e7f1f8',31)
text(400,784,'按行为分别抽取，保留各自阶段与证据',28,MUTED)
def action(y,id,stage,tool,source,color,fill):
    rect(910,y,650,214,'white',color,15)
    band(925,y+13,130,43,id,color,fill,30)
    text(1080,y+36,stage,34,color,True,'lm')
    text(935,y+91,'甲国 → 乙国  |  '+tool,32,INK,True,'lm')
    text(935,y+140,'原文依据：'+source,28,INK,False,'lm')
    text(935,y+184,'日期字段、证据位置与处理来源随动作保存',25,MUTED,False,'lm')
# Evidence-to-action links and merge lines are explicit and color-consistent.
line([(725,487),(812,487),(812,439),(910,439)],BLUE,True)
line([(725,544),(840,544),(840,725),(910,725)],ORANGE,True)
line([(725,1059),(812,1059),(812,1023),(910,1023)],BLUE,True)
action(332,'动作A1','新增或升级','出口限制','文章A · 证据①',BLUE,'#e1eef8')
action(618,'动作A2','准备','进口限制计划','文章A · 证据②',ORANGE,'#fff0db')
action(916,'动作B1','新增或升级','出口限制','文章B · 证据③',BLUE,'#e1eef8')
line([(1560,439),(1800,439)],BLUE,True)
line([(1560,1023),(1682,1023),(1682,500),(1800,500)],BLUE,True)
line([(1560,725),(1800,725)],ORANGE,True)
def event(y,id,title,stage,source,color,fill):
    rect(1813,y+12,610,221,'#e6edf3','#e6edf3',15)
    rect(1800,y,610,221,'white',color,15)
    icon(1822,y+25,'layers',color)
    text(1905,y+45,id+'  '+title,33,color,True,'lm')
    text(1825,y+104,'甲国 → 乙国  |  '+stage,30,INK,True,'lm')
    text(1825,y+152,source,28,INK,False,'lm')
    text(1825,y+194,'保留关联文章、动作和全部证据',26,MUTED,False,'lm')
event(330,'事件E1','出口限制','新增或升级','动作A1 + 动作B1 → 归并为同一事件',BLUE,'#e1eef8')
event(618,'事件E2','进口限制计划','准备','动作A2 → 保留为另一事件',ORANGE,'#fff0db')
rect(1800,920,610,214,'#f1f7fa','#b8cedd',15)
text(2105,960,'归并判断依据',35,NAVY,True)
text(2105,1011,'施加方 · 目标 · 工具 · 阶段 · 时间',27)
text(2105,1058,'14天固定首日窗口内组织相关记录',27)
text(2105,1100,'阶段或措施不同，不因同文出现而合并',25,MUTED)
text(1250,1220,'示例关系：2篇文章 → 3条动作 → 2个事件；用于说明结构，不代表真实政策案例',31,INK,True)
line([(75,1266),(2420,1266)],'#b8cbd9')

# Lower band explains exactly what is retained through the transformation.
rect(60,1310,1090,486,'#f3f8fc','#a9c6da',18)
icon(86,1338,'search',BLUE)
text(177,1363,'证据对应：从归并事件返回原文',39,NAVY,True,'lm')
for x,w,s in [(90,210,'事件E1'),(370,280,'动作A1 / B1'),(720,385,'文章A / B及证据')]:
    band(x,1430,w,64,s,BLUE,'#dfedf7',29)
line([(300,1462),(370,1462)],BLUE,True);line([(650,1462),(720,1462)],BLUE,True)
text(95,1542,'每条动作保留：文档ID、逐字引文、起止字符位置。',30,INK,False,'lm')
text(95,1594,'网页依据字符位置高亮证据，并保留对应原文版本。',30,INK,False,'lm')
text(95,1655,'归并后仍保留各篇报道的独立证据，不以摘要替代原文。',28,MUTED,False,'lm')
band(90,1714,1030,51,'证据可定位 ≠ 字段判断必然正确；语义仍需结合上下文核查',BLUE,'#e1eef7',27)

rect(1190,1310,1250,486,'#f7f4fb','#c3add9',18)
icon(1219,1338,'calendar',PURPLE)
text(1310,1363,'时间对应：分别记录，不混用日期',39,PURPLE,True,'lm')
time_rows=[('新闻发布日期','报道标注的发布时间','文章层'),('政策相关日期','宣布日、生效日等；按原文记录','动作层'),('信息可用日期','结合可信发布日期与GDELT首次观测日','动作与事件层')]
for i,(label,desc,level) in enumerate(time_rows):
    y=1430+i*82
    band(1220,y,245,61,label,PURPLE,'#eae0f4',28)
    text(1490,y+31,desc,26,INK,False,'lm')
text(1220,1714,'特征：仅使用当时已可用信息；计数标签：按首次可用时间收录。',27,INK,False,'lm')
text(1220,1757,'未来生效日不等于首次可用日；日期不明时保留未知状态。',27,MUTED,False,'lm')
band(60,1835,2380,66,'统一数据链：文档ID → 动作ID → 事件ID；全过程保留处理来源、证据类型、审核状态与日期依据',BLUE,'#e7f0f7',32)
text(1250,1931,'注：箭头表示记录间的对应与归并关系；同一事件的不同报道分别保留新闻时间和原文证据。',27,MUTED)
svg.append('</svg>')
im.save(OUT/'图2_文章动作事件转换示意图.png',dpi=(300,300))
(OUT/'图2_文章动作事件转换示意图.svg').write_text('\n'.join(svg),encoding='utf-8')
im.resize((1500,1182),Image.Resampling.LANCZOS).save(OUT/'图2_预览.png')
print('Created figure 2 PNG and SVG')
