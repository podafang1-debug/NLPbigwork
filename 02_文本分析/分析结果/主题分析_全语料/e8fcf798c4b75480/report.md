# 制裁新闻主题分析运行报告

## 实际运行范围

输入 12243 篇，筛选后 11852 篇，本次使用 11852 篇。
这是候选新闻样本的回顾性探索；抽样比例、语言识别和网页缺失限制外推。

## 实验执行状态

|实验|状态|说明|
|---|---|---|
|tfidf_document|complete|reused completed fit on identical frozen full-corpus inputs|
|semantic_document|complete|reused completed fit on identical frozen full-corpus inputs|
|semantic_segments|complete|automatic analysis; human review pending|
|semantic_evidence|complete|automatic analysis; human review pending|
|semantic_bertopic|complete|automatic analysis; human review pending|

## tfidf_document

单元数：11852；主题数：6；未分配单元比例：0.0%。
文章覆盖：11852/11852。内部轮廓系数：0.12589626445237412（仅本表示空间诊断）。

主题名称为自动关键词，尚未人工确认；片段字符占比与聚类分数均不是正确概率。

- T0：china / chinese / hong；1725篇文章。
- T1：said / trump / state；3198篇文章。
- T2：sanctions / russia / iran；2106篇文章。
- T3：china / chinese / ai；1567篇文章。
- T4：china / chinese / taiwan；2601篇文章。
- T5：canada / canadian / tariffs；655篇文章。

![主题规模](experiments/tfidf_document/figures/topic_sizes.png)

## semantic_document

单元数：11852；主题数：6；未分配单元比例：0.0%。
文章覆盖：11852/11852。内部轮廓系数：0.071731336414814（仅本表示空间诊断）。

主题名称为自动关键词，尚未人工确认；片段字符占比与聚类分数均不是正确概率。

- T0：china / chinese / said；1713篇文章。
- T1：australia / australian / china；877篇文章。
- T2：china / chinese / said；2709篇文章。
- T3：canada / canadian / said；949篇文章。
- T4：sanctions / said / russia；2286篇文章。
- T5：said / trump / state；3318篇文章。

![主题规模](experiments/semantic_document/figures/topic_sizes.png)

## semantic_segments

单元数：57418；主题数：6；未分配单元比例：0.0%。
文章覆盖：11852/11852。内部轮廓系数：0.02675086259841919（仅本表示空间诊断）。

主题名称为自动关键词，尚未人工确认；片段字符占比与聚类分数均不是正确概率。

- T0：canada / canadian / said；1190篇文章。
- T1：china / chinese / said；2856篇文章。
- T2：said / trump / people；5168篇文章。
- T3：china / chinese / hong；2907篇文章。
- T4：china / taiwan / chinese；3069篇文章。
- T5：sanctions / said / russia；3443篇文章。

![主题规模](experiments/semantic_segments/figures/topic_sizes.png)

## semantic_evidence

单元数：8068；主题数：6；未分配单元比例：0.0%。
文章覆盖：4722/11852。内部轮廓系数：0.08413185179233551（仅本表示空间诊断）。

主题名称为自动关键词，尚未人工确认；片段字符占比与聚类分数均不是正确概率。

- T0：tariffs / trump / canada；619篇文章。
- T1：russia / sanctions / russian；765篇文章。
- T2：china / chinese / companies；1291篇文章。
- T3：china / sanctions / chinese；1270篇文章。
- T4：australian / australia / china；421篇文章。
- T5：sanctions / iran / iranian；996篇文章。

![主题规模](experiments/semantic_evidence/figures/topic_sizes.png)

## semantic_bertopic

单元数：11852；主题数：175；未分配单元比例：29.8%。
文章覆盖：8324/11852。内部轮廓系数：0.11317127197980881（仅本表示空间诊断）。

主题名称为自动关键词，尚未人工确认；片段字符占比与聚类分数均不是正确概率。

- T0：china / xi / beijing；372篇文章。
- T1：trump / updated / police；323篇文章。
- T2：hong / kong / hong kong；283篇文章。
- T3：india / indian / canada；249篇文章。
- T4：consulate / houston / chengdu；210篇文章。
- T5：canada / chong / canadian；198篇文章。
- T6：korea / north / north korea；159篇文章。
- T7：iran / iranian / tehran；138篇文章。
- T8：israel / gaza / israeli；128篇文章。
- T9：australian / australia / barley；127篇文章。
- T10：nvidia / chips / ai；122篇文章。
- T11：sea / china sea / south china；119篇文章。
- T12：taiwan / pelosi / island；111篇文章。
- T13：canada / tariffs / carney；109篇文章。
- T14：tiktok / app / bytedance；106篇文章。
- T15：coronavirus / cases / health；104篇文章。
- T16：balloon / spy / spy balloon；104篇文章。
- T17：xinjiang / uyghur / uyghurs；97篇文章。
- T18：icc / court / crimes；90篇文章。
- T19：index / rate / rs；88篇文章。
- T20：boeing / taiwan / raytheon；87篇文章。
- T21：semiconductor / chip / chips；85篇文章。
- T22：venezuela / maduro / venezuelan；85篇文章。
- T23：coal / ore / iron ore；80篇文章。
- T24：japan / japanese / takaichi；80篇文章。
- T25：canadians / travel / tourism；80篇文章。
- T26：oil / iranian / iranian oil；79篇文章。
- T27：australia / australian / morrison；77篇文章。
- T28：usaid / aid / foreign aid；76篇文章。
- T29：albanese / australia / australian；74篇文章。
- T30：russia / ukraine / moscow；72篇文章。
- T31：cartel / drug / mexico；71篇文章。
- T32：ai / deepseek / openai；71篇文章。
- T33：wine / spirits / alcohol；71篇文章。
- T34：religious / human rights / rights；71篇文章。
- T35：ukraine / ukrainian / russian；69篇文章。
- T36：star / reveals / film；65篇文章。
- T37：russia / russian / sanctions；63篇文章。
- T38：quad / albanese / biden；59篇文章。
- T39：virus / lab / wuhan；58篇文章。
- T40：cyber / hackers / cybersecurity；57篇文章。
- T41：airlines / travel / flights；56篇文章。
- T42：rare / earths / rare earths；56篇文章。
- T43：water / fukushima / plant；55篇文章。
- T44：xinjiang / human rights / rights；53篇文章。
- T45：australia / inquiry / australian；52篇文章。
- T46：huawei / smartphone / apple；52篇文章。
- T47：iranian / iran / human rights；50篇文章。
- T48：afghanistan / taliban / afghan；49篇文章。
- T49：cotton / xinjiang / forced；49篇文章。
- T50：oil / russian oil / russian；49篇文章。
- T51：seafood / japanese / fukushima；48篇文章。
- T52：school / education / schools；46篇文章。
- T53：huawei / 5g / uk；45篇文章。
- T54：pompeo / china / sanctions；45篇文章。
- T55：harvard / students / universities；43篇文章。
- T56：d8 / d9 / yemen；42篇文章。
- T57：minister / canada / trudeau；42篇文章。
- T58：west bank / israeli / israel；42篇文章。
- T59：nuclear / treaty / nuclear weapons；42篇文章。
- T60：haley / desantis / republican；41篇文章。
- T61：memorial / japan / korean；41篇文章。
- T62：pakistan / missile / ballistic；41篇文章。
- T63：companies / cfius / list；41篇文章。
- T64：fentanyl / drug / drugs；40篇文章。
- T65：wine / australian / australian wine；40篇文章。
- T66：king / luther / martin luther；40篇文章。
- T67：lincoln / slavery / confederate；40篇文章。
- T68：starbucks / workers / union；39篇文章。
- T69：tested / coronavirus / trump；39篇文章。
- T70：sudan / ethiopia / rsf；36篇文章。
- T71：steel / nippon / nippon steel；36篇文章。
- T72：facebook / advertising / hate；36篇文章。
- T73：xinjiang / forced labor / forced；35篇文章。
- T74：ofac / sanctions / compliance；35篇文章。
- T75：taiwan / arms / arms sales；35篇文章。
- T76：india / border / indian；34篇文章。
- T77：university / students / campus；33篇文章。
- T78：sri / lanka / sri lanka；33篇文章。
- T79：farmers / soybeans / farm；32篇文章。
- T80：hurricane / storm / snow；32篇文章。
- T81：ireland / irish / st patrick；31篇文章。
- T82：climate / climate change / paris；31篇文章。
- T83：white house / white / cnn；30篇文章。
- T84：bud / bud light / light；30篇文章。
- T85：federal / social security / cuts；30篇文章。
- T86：blackrock / esg / texas；30篇文章。
- T87：canadian / products / boycott；30篇文章。
- T88：iran / treasury / iranian；29篇文章。
- T89：georgian / georgia / kobakhidze；29篇文章。
- T90：russia / chinese companies / companies；29篇文章。
- T91：lgbtq / trans / gender；28篇文章。
- T92：musk / tesla / twitter；28篇文章。
- T93：cair / bds / boycott；28篇文章。
- T94：summit / americas / summit americas；27篇文章。
- T95：yoon / martial law / martial；27篇文章。
- T96：france / aukus / french；27篇文章。
- T97：myanmar / myanmar military / military；26篇文章。
- T98：ron unz / unz / trump；26篇文章。
- T99：texas / secession / texans；26篇文章。
- T100：royal commission / nsw / royal；25篇文章。
- T101：alberta / referendum / albertans；25篇文章。
- T102：kimmel / jimmy / jimmy kimmel；24篇文章。
- T103：ukraine / zelenskyy / zelensky；23篇文章。
- T104：los angeles / angeles / los；23篇文章。
- T105：maine / canada / canadians；23篇文章。
- T106：ukraine / russia / russian；23篇文章。
- T107：hanwha / shipbuilding / hanwha ocean；23篇文章。
- T108：tariffs / tariff / mexico；23篇文章。
- T109：belarus / belarusian / lukashenko；22篇文章。
- T110：iran / tehran / beijing；22篇文章。
- T111：trips / students / school；22篇文章。
- T112：uk / human rights / human；22篇文章。
- T113：tibetan / tibet / lama；21篇文章。
- T114：growth / property / developers；21篇文章。
- T115：cooperation / mao ning / ning；21篇文章。
- T116：mexico / mexican / beach；21篇文章。
- T117：olympics / games / diplomatic boycott；21篇文章。
- T118：oil / opec / crude；20篇文章。
- T119：immigration / arizona / immigrants；20篇文章。
- T120：india / indian / products；20篇文章。
- T121：mexico / corn / mexican；20篇文章。
- T122：nvidia / ai / revenue；19篇文章。
- T123：atlanta / buckhead / crime；19篇文章。
- T124：hiv / aids / health；19篇文章。
- T125：election / georgia / kemp；19篇文章。
- T126：labor / greens / bandt；19篇文章。
- T127：thailand / tourists / chinese tourists；18篇文章。
- T128：iran / tehran / iran china；18篇文章。
- T129：cuba / cuban / canel；18篇文章。
- T130：walgreens / abortion / mifepristone；18篇文章。
- T131：yamaguchi / japanese / japan；18篇文章。
- T132：secession / new hampshire / hampshire；18篇文章。
- T133：nigeria / mining / nigerian；18篇文章。
- T134：evs / chinese evs / vehicles；17篇文章。
- T135：bodies / baja / missing；17篇文章。
- T136：akane / icc / japan；17篇文章。
- T137：eu / european / xinjiang；17篇文章。
- T138：illinois / indiana / counties；17篇文章。
- T139：35 / bangkok / yesterday；17篇文章。
- T140：haiti / haitian / gangs；17篇文章。
- T141：foreign sanctions / law / legal；17篇文章。
- T142：korea / south korea / south；17篇文章。
- T143：voting / georgia / voting rights；16篇文章。
- T144：polk / mexico / texas；16篇文章。
- T145：church / nicaragua / archbishop；16篇文章。
- T146：russian / japan / russia；16篇文章。
- T147：technological / technology / china；16篇文章。
- T148：400 / caatsa / defence；16篇文章。
- T149：festival / writers / sxsw；16篇文章。
- T150：lithuania / lithuanian / vilnius；16篇文章。
- T151：target / boycotts / boycott；16篇文章。
- T152：water / drought / california；16篇文章。
- T153：taiwan / general assembly / assembly；15篇文章。
- T154：epstein / jeffrey / maxwell；15篇文章。
- T155：ecuador / noboa / mexico；15篇文章。
- T156：treaty / open skies / skies；15篇文章。
- T157：turkey / turkish / ankara；15篇文章。
- T158：putin / russian / russia；15篇文章。
- T159：plaintiff / doe / unc；15篇文章。
- T160：closures / missions / ambassadors；14篇文章。
- T161：nt / prize / store；14篇文章。
- T162：snap / benefits / food；14篇文章。
- T163：vaping / vapes / smoking；14篇文章。
- T164：albanese / rapporteur / francesca albanese；14篇文章。
- T165：kmt / taiwanese / taiwan；13篇文章。
- T166：furuya / iwasaki / japanese；13篇文章。
- T167：africa / read / african；13篇文章。
- T168：bangladesh / rab / dhaka；13篇文章。
- T169：medibank / ermakov / ransomware；13篇文章。
- T170：steel / ambassador / seoul；13篇文章。
- T171：corruption / liberia / weah；12篇文章。
- T172：syria / assad / al；12篇文章。
- T173：netflix / musk / gervais；12篇文章。
- T174：melbourne / covid / victoria；12篇文章。

![主题规模](experiments/semantic_bertopic/figures/topic_sizes.png)

## 统计解释与未完成验证

- 国家对、措施和主题均可多重归属，份额不要求加总为1。小样本组份额留空，不补零。
- 时间趋势只使用 temporal_eligible 且日期已知的文章；政策时间与报道可用时间分别保存。
- 事件主题由覆盖其动作证据的单元映射；全文单元的事件归属较粗，需人工核验。
- bootstrap区间仅描述样本内重采样变动，不覆盖抓取缺失和候选选择偏差。
- review目录是待人工填写的材料；没有填写之前，不报告人工准确率或多标签F1。
- llm_requests目录是待执行的大模型任务；未配置服务时，不声称已完成模型命名或审校。
- 本模块未训练未来30天风险模型，不制造负例；online命令仅评估冻结主题对后续报道的分配。

## 复现

配置、输入哈希和软件版本见 audit；实验配置和向量元信息见各实验目录。
