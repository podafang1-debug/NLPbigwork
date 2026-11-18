Add-Type -AssemblyName System.Drawing
$outDir = $PSScriptRoot
$bmp = New-Object System.Drawing.Bitmap(2600,2050)
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.Clear([System.Drawing.Color]::White)
$g.SmoothingMode = 'AntiAlias'
$g.TextRenderingHint = 'AntiAliasGridFit'
$script:svg = [System.Collections.Generic.List[string]]::new()
$script:svg.Add('<svg xmlns="http://www.w3.org/2000/svg" width="2600" height="2050" viewBox="0 0 2600 2050"><rect width="2600" height="2050" fill="white"/>')
function Esc([string]$s) { [System.Security.SecurityElement]::Escape($s) }
function TextAt([string]$s,[float]$x,[float]$y,[float]$size=30,[string]$color='#172C48',[bool]$bold=$false,[bool]$center=$false) {
 $style = if($bold){[System.Drawing.FontStyle]::Bold}else{[System.Drawing.FontStyle]::Regular}
 $font = [System.Drawing.Font]::new('Microsoft YaHei UI',$size,$style,[System.Drawing.GraphicsUnit]::Pixel)
 $brush = [System.Drawing.SolidBrush]::new([System.Drawing.ColorTranslator]::FromHtml($color))
 $fmt = [System.Drawing.StringFormat]::new()
 if($center){$fmt.Alignment=[System.Drawing.StringAlignment]::Center}
 $g.DrawString($s,$font,$brush,[System.Drawing.PointF]::new($x,$y),$fmt)
 $anchor=if($center){'middle'}else{'start'}
 $weight=if($bold){'700'}else{'400'}
 $script:svg.Add("<text x=`"$x`" y=`"$($y+$size)`" font-family=`"Microsoft YaHei UI,Microsoft YaHei,sans-serif`" font-size=`"$size`" font-weight=`"$weight`" fill=`"$color`" text-anchor=`"$anchor`">$(Esc $s)</text>")
 $font.Dispose();$brush.Dispose();$fmt.Dispose()
}
function Rect([float]$x,[float]$y,[float]$w,[float]$h,[string]$fill,[string]$stroke='#C8D8EA',[float]$width=2) {
 $b=[System.Drawing.SolidBrush]::new([System.Drawing.ColorTranslator]::FromHtml($fill));$p=[System.Drawing.Pen]::new([System.Drawing.ColorTranslator]::FromHtml($stroke),$width)
 $g.FillRectangle($b,$x,$y,$w,$h);$g.DrawRectangle($p,$x,$y,$w,$h)
 $script:svg.Add("<rect x=`"$x`" y=`"$y`" width=`"$w`" height=`"$h`" rx=`"8`" fill=`"$fill`" stroke=`"$stroke`" stroke-width=`"$width`"/>")
 $b.Dispose();$p.Dispose()
}
function Arrow([array]$pts,[string]$color='#2164A8',[bool]$dash=$false) {
 $p=[System.Drawing.Pen]::new([System.Drawing.ColorTranslator]::FromHtml($color),4)
 if($dash){$p.DashStyle='Dash'}
 $arr=[System.Drawing.PointF[]]@($pts | ForEach-Object {[System.Drawing.PointF]::new($_[0],$_[1])})
 $g.DrawLines($p,$arr)
 $end=$pts[-1];$prev=$pts[-2];$angle=[Math]::Atan2($end[1]-$prev[1],$end[0]-$prev[0]);$len=17;$spread=.5
 $a=@(($end[0]-$len*[Math]::Cos($angle-$spread)),($end[1]-$len*[Math]::Sin($angle-$spread)))
 $b=@(($end[0]-$len*[Math]::Cos($angle+$spread)),($end[1]-$len*[Math]::Sin($angle+$spread)))
 $tri=[System.Drawing.PointF[]]@([System.Drawing.PointF]::new($end[0],$end[1]),[System.Drawing.PointF]::new($a[0],$a[1]),[System.Drawing.PointF]::new($b[0],$b[1]))
 $brush=[System.Drawing.SolidBrush]::new([System.Drawing.ColorTranslator]::FromHtml($color));$g.FillPolygon($brush,$tri)
 $coords=($pts | ForEach-Object {"$($_[0]),$($_[1])"}) -join ' '
 $d=if($dash){'stroke-dasharray="10 7"'}else{''}
 $script:svg.Add("<polyline points=`"$coords`" fill=`"none`" stroke=`"$color`" stroke-width=`"4`" $d/><polygon points=`"$($end[0]),$($end[1]) $($a[0]),$($a[1]) $($b[0]),$($b[1])`" fill=`"$color`"/>")
 $p.Dispose();$brush.Dispose()
}
function Card($x,$y,$w,$h,$title,$lines,$accent='#2164A8',$fill='#F4F8FD',$size=29) {
 Rect $x $y $w $h $fill $accent
 Rect $x $y $w 58 $accent $accent
 TextAt $title ($x+$w/2) ($y+8) 33 '#FFFFFF' $true $true
 $yy=$y+77
 foreach($line in $lines){TextAt $line ($x+$w/2) $yy $size '#172C48' $false $true;$yy+=43}
}
function Tag($letter,$x,$y,$color='#687C92') {
 Rect ($x-23) ($y-22) 46 44 '#FFFFFF' $color 3
 TextAt $letter $x ($y-20) 31 $color $true $true
}
function Band($num,$title,$y,$h) {
 Rect 35 $y 2530 $h '#FFFFFF' '#D0DCEC'
 Rect 35 $y 170 $h '#EDF3FA' '#D0DCEC'
 TextAt $num 120 ($y+20) 43 '#174C85' $true $true
 $yy=$y+91
 foreach($line in $title){TextAt $line 120 $yy 32 '#174C85' $true $true;$yy+=45}
}
TextAt '图1 总体研究框架' 1300 20 62 '#102B4B' $true $true
TextAt '基于GDELT 2.0数据集和大语言模型的环太平洋经济制裁事件预测研究' 1300 100 36 '#243E5B' $true $true
Band '01' @('数据准备') 175 275
Band '02' @('文本抽取','与事件构建') 480 460
Band '03' @('时间特征','与回顾性','预测实验') 970 690
Band '04' @('交互展示','与证据追溯') 1690 220

Card 260 200 650 145 'GDELT 2.0关联记录' @('事件类别、参与方、日期、新闻链接')
Card 1000 200 650 145 '候选筛选与正文整理' @('相关性筛选、正文获取、去重与质量检查')
Card 1740 200 760 145 '固定候选语料' @('1,800篇新闻；保留正文与来源信息')
Arrow @(@(910,270),@(1000,270));Arrow @(@(1650,270),@(1740,270))
TextAt '核心七国：中国、美国、日本、韩国、澳大利亚、加拿大、墨西哥' 1380 360 30 '#294B6D' $false $true
TextAt '上游主要研究时段：2020.01.01—2026.09.30；GDELT编码仅作检索线索，不直接作为真实标签' 1380 405 27 '#536B83' $false $true

Card 260 530 430 230 '全文结构化抽取' @('施加方、直接目标','措施、阶段、日期','从全文逐项识别政策动作') '#2164A8' '#F4F8FD' 28
Card 760 530 470 230 '模型辅助全文审校' @('研究范围核验、字段校验','逐字证据匹配与位置保存','不等同于外部事实核验') '#2164A8' '#F4F8FD' 28
Card 1300 530 450 230 '跨报道事件归并' @('合并同一政策的重复报道','当前结果：','2,861条动作｜414个事件') '#2164A8' '#F4F8FD' 28
Arrow @(@(2120,345),@(2120,465),@(475,465),@(475,530))
Arrow @(@(690,640),@(760,640));Arrow @(@(1230,640),@(1300,640))
Tag 'A' 1718 560
Rect 760 805 990 92 '#EDF4FC' '#8DAED0'
TextAt '新闻正文与已定位证据' 1255 814 32 '#174C85' $true $true
TextAt '用于辅助分析及原文查询' 1255 857 27 '#536B83' $false $true
Arrow @(@(995,760),@(995,805))
Tag 'C' 1700 850
Card 1840 530 660 367 '辅助分析' @('主题：TF-IDF与四种语义分析方法','英语冻结输入1,233篇；清洁统计1,222篇','情感审核40篇文章；立场审核43条动作','AI辅助审核，非独立人工金标准','仅用于解释和展示，不进入预测特征') '#7952A8' '#F8F5FC' 27
Arrow @(@(1750,850),@(1795,850),@(1795,690),@(1840,690)) '#7952A8' $true
Tag 'B' 2450 865 '#7952A8'

Card 580 1000 1640 154 '国家对周特征' @('核心七国、排除自环：42个有向国家对｜14,784行周特征','过去7／30／90天新闻数量、政策阶段提及及措施类型等') '#2164A8' '#F4F8FD' 27
Arrow @(@(1525,760),@(1770,760),@(1770,985),@(1550,985),@(1550,1000))
Arrow @(@(475,760),@(475,1070),@(580,1070))
Rect 290 1160 2175 90 '#EAF1FA' '#D0DCEC'
TextAt '仅使用观测日及之前可获得的信息；训练标签窗口先于测试起点' 1377 1170 29 '#294B6D' $false $true
TextAt '按时间划分训练与评价，仅评价未来30天窗口完整且满足时间条件的记录' 1377 1210 28 '#294B6D' $false $true
Arrow @(@(1377,1250),@(1377,1268),@(800,1268),@(800,1290))
Arrow @(@(1377,1268),@(1960,1268),@(1960,1290))
Card 260 1290 1080 335 '未来30天事件收录计数预测' @('历史周特征 → 模型 → 预测计数','实际计数依据：336个核心七国时间合格事件','按首次信息可用日期统计，不等同于政策生效日','训练均值、过去90天计数÷3、三种泊松回归','3阶段 × 3时段 × 5方法＝45组比较','评价：MAE、泊松偏差、非零目标误差') '#B86017' '#FFF8EF' 28
Card 1410 1290 1090 335 '国家对优先筛选实验' @('每周：历史特征 → 逻辑回归评分 → 排序','取前10%并向上取整；42个均可评价时取前5个','事后核对未来30天已收录的新增或升级事件','标签依据：113个严格正例事件（非周观测数）','召回率＝前列命中数÷全部可评价正例观测数','未标记观测不等于确认无事件') '#B86017' '#FFF8EF' 27

Card 260 1730 490 140 '历史事件展示' @('国家关系图、事件时间线') '#2164A8' '#F4F8FD' 27
Tag 'A' 705 1758
Card 820 1730 490 140 '预测结果展示' @('收录计数、国家对排序') '#2164A8' '#F4F8FD' 27
Card 1380 1730 535 140 '辅助分析展示' @('主题、情感与立场') '#7952A8' '#F8F5FC' 27
Tag 'B' 1870 1758 '#7952A8'
Card 1985 1730 515 140 '原文证据查询' @('新闻正文、证据片段与高亮') '#2164A8' '#F4F8FD' 26
Tag 'C' 2455 1758
Arrow @(@(800,1625),@(800,1680),@(980,1680),@(980,1730)) '#687C92'
Arrow @(@(1955,1625),@(1955,1670),@(1160,1670),@(1160,1730)) '#687C92'

TextAt '图例：蓝色实线为主流程；紫色虚线为辅助分支；灰色箭头为预测展示引用。' 1300 1930 27 '#536B83' $false $true
TextAt '同字母标签表示展示来源：A 归并事件；B 辅助分析；C 新闻正文与证据。' 1300 1970 27 '#536B83' $false $true
TextAt '解释边界：未收录不等于无事件；收录计数及排序分数不等于现实制裁发生概率。' 1300 2010 27 '#172C48' $true $true
$script:svg.Add('</svg>')
$bmp.Save((Join-Path $outDir '图1_总体研究框架_修订版.png'),[System.Drawing.Imaging.ImageFormat]::Png)
[System.IO.File]::WriteAllLines((Join-Path $outDir '图1_总体研究框架_修订版.svg'),$script:svg,[System.Text.UTF8Encoding]::new($false))
$g.Dispose();$bmp.Dispose()
