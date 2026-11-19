import fs from 'node:fs/promises';
import path from 'node:path';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
const packages=process.env.CODEX_WORKSPACE_NODE_MODULES;
if(!packages)throw Error('Set CODEX_WORKSPACE_NODE_MODULES to bundled node_modules');
const require=createRequire(path.join(packages,'package.json'));
const {chromium}=require('playwright');
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..','..');
const base=process.env.COURSEWORK_TEST_BASE_URL||'http://127.0.0.1:8765';
const out=path.join(root,'tmp','course_browser_checks');await fs.mkdir(out,{recursive:true});
const browser=await chromium.launch({channel:'msedge',headless:true});
const page=await browser.newPage({viewport:{width:1440,height:1000}});const errors=[];const checks=[];
page.on('pageerror',error=>errors.push(String(error)));
function ok(value,description){if(!value)throw Error(description);checks.push(description)}
try{
 await page.goto(base+'/',{waitUntil:'networkidle'});
 const health=await (await page.request.get(base+'/v1/health')).json();
 await page.waitForFunction(({version,events})=>{
   const text=document.querySelector('#data-version')?.textContent||'';
   return text.includes(version)&&text.includes(events+'个事件');
 },{version:health.data_version,events:health.events});
 ok(await page.locator('#events article').count()===40,'首次40项分页');
 await page.screenshot({path:path.join(out,'系统首页.png')});
 await page.locator('#more').click();await page.waitForFunction(()=>document.querySelectorAll('#events article').length===80);checks.push('继续加载分页');
 await page.locator('#source').selectOption('USA');await page.locator('#target').selectOption('CHN');
 await page.locator('#phase').selectOption('relief');await page.locator('#filters button[type="submit"],#filters button:not([type])').click();
 await page.waitForLoadState('networkidle');
 await page.waitForFunction(()=>[...document.querySelectorAll('#events article small')].every(n=>n.textContent.includes('缓和')));
 ok((await page.locator('#events article small').allTextContents()).every(t=>t.includes('缓和')),'国家与阶段筛选');
 await page.waitForFunction(()=>{const rows=document.querySelectorAll('#counts table tr');return rows.length===2&&rows[1].textContent.includes('USA → CHN')&&rows[1].textContent.includes('缓和')&&document.querySelectorAll('#rank li').length===1});
 const countRows=await page.locator('#counts table tr').allTextContents();
 ok(countRows.length===2&&countRows[1].includes('USA → CHN')&&countRows[1].includes('缓和'),'国家与阶段同步计数回测');
 ok(await page.locator('#rank li').count()===1,'国家对同步排序');
 const dates=await page.locator('#forecast-date option').evaluateAll(nodes=>nodes.map(n=>n.value).filter(Boolean));
 await page.locator('#forecast-date').selectOption(dates[dates.length-1]);
 await page.waitForFunction(day=>document.querySelector('#counts').textContent.includes(day),dates[dates.length-1]);
 ok((await page.locator('#rank').innerText()).includes(dates[dates.length-1]),'预测基准日期同步两项任务');
 await page.locator('#forecast-method').selectOption('poisson_reliable_signals');await page.waitForFunction(()=>document.querySelectorAll('#counts table tr').length===2&&document.querySelectorAll('#rank li').length===1);
 ok((await page.locator('#counts table tr').count())===2,'计数方法切换');
 await page.locator('#forecast-date').selectOption('');
 ok((await page.locator('#processing-summary').innerText()).includes('10443篇补标'),'补标数据流展示');
 await page.locator('#reset').click();await page.waitForLoadState('networkidle');
 await page.locator('#graph .edge').first().click({force:true});await page.waitForLoadState('networkidle');
 ok((await page.locator('#source').inputValue())!==''&&(await page.locator('#target').inputValue())!=='','点击图边联动');
 await page.locator('#events article button').first().click();
 await page.waitForFunction(()=>document.querySelector('.event-fields'));
 ok((await page.locator('#detail').innerText()).includes('产品或行业'),'事件补充字段');
 await page.getByRole('button',{name:'读取全文并高亮证据'}).first().click();
 await page.waitForFunction(()=>document.querySelector('#detail mark'));
 ok(await page.locator('#detail mark').count()>0,'原文展开与高亮');
 await page.locator('#detail').screenshot({path:path.join(out,'事件证据.png')});
 ok(await page.locator('#course-analysis img').count()===4,'主题立场与预测图表接入');
 await page.locator('#topic-summaries summary').first().click();
 ok(await page.locator('#topic-summaries details[open] blockquote').count()>0,'主题简介逐字证据展开');
 await page.locator('#course-analysis').screenshot({path:path.join(out,'分析图表.png')});
 await page.setViewportSize({width:390,height:844});await page.locator('#reset').click();await page.waitForLoadState('networkidle');
 ok(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1),'窄屏无水平溢出');
 await page.screenshot({path:path.join(out,'窄屏展示.png')});
 await page.route('**/v1/graph?**',route=>route.fulfill({status:503,body:'Temporary test failure'}));
 await page.locator('#reset').click();await page.waitForFunction(()=>document.querySelector('#status').textContent.includes('读取失败'));
 checks.push('接口失败提示');await page.unroute('**/v1/graph?**');
 await page.locator('#reset').click();await page.waitForFunction(()=>document.querySelector('#status').textContent.includes('当前筛选'));
 checks.push('故障恢复');await page.waitForLoadState('networkidle');
 // Controlled gates deliver old responses after newer filters, without timing guesses.
 const gate=()=>{let resolve;const promise=new Promise(r=>resolve=r);return {promise,resolve}};
 const submit=async(source,target)=>{
  await page.locator('#source').selectOption(source);await page.locator('#target').selectOption(target);
  await page.locator('#phase').selectOption('');
  await page.locator('#filters button:not([type])').click();
 };
 for(const endpoint of ['graph','events']){
  const arrived=gate(),release=gate(),finished=gate();let held=false;
  const pattern='**/v1/'+endpoint+'?**';
  await page.route(pattern,async route=>{
   const q=new URL(route.request().url()).searchParams;
   if(!held&&q.get('source')==='USA'&&q.get('target')==='CHN'&&(!q.has('offset')||q.get('offset')==='0')){
    held=true;const response=await route.fetch();arrived.resolve();await release.promise;
    await route.fulfill({response});finished.resolve();
   }else await route.continue();
  });
  await submit('USA','CHN');await arrived.promise;
  await submit('CHN','USA');
  await page.waitForFunction(()=>document.querySelector('#events article button')?.textContent.includes('中国 → 美国')&&document.querySelector('#rank li')?.textContent.includes('CHN → USA'));
  const before=await page.locator('#events article').evaluateAll(nodes=>nodes.map(n=>n.dataset.eventId));
  release.resolve();await finished.promise;await page.waitForLoadState('networkidle');
  ok(JSON.stringify(before)===JSON.stringify(await page.locator('#events article').evaluateAll(nodes=>nodes.map(n=>n.dataset.eventId))),'过时'+endpoint+'响应不覆盖当前筛选');
  ok((await page.locator('#graph .edge title').allTextContents()).every(t=>t.includes('CHN → USA')),'关系图保持最新国家对 '+endpoint);
  await page.unroute(pattern);
 }
 // Old event details must not reappear after resetting filters.
 {
  const arrived=gate(),release=gate(),finished=gate();let held=false;
  await page.route('**/v1/events/*',async route=>{
   if(!held){held=true;const response=await route.fetch();arrived.resolve();await release.promise;await route.fulfill({response});finished.resolve()}
   else await route.continue();
  });
  await page.locator('#events article button').first().click();await arrived.promise;
  await page.locator('#reset').click();await page.waitForFunction(()=>document.querySelectorAll('#events article').length===40);
  release.resolve();await finished.promise;await page.waitForLoadState('networkidle');
  ok(await page.locator('#detail .event-fields').count()===0,'切换筛选后旧详情不重新出现');
  await page.unroute('**/v1/events/*');
 }
 // Two rapid clicks produce one page request and no duplicate IDs.
 {
  const arrived=gate(),release=gate(),finished=gate();let requests=0;
  await page.route('**/v1/events?**',async route=>{
   if(new URL(route.request().url()).searchParams.get('offset')==='40'){
    requests++;const response=await route.fetch();arrived.resolve();await release.promise;await route.fulfill({response});finished.resolve();
   }else await route.continue();
  });
  await page.evaluate(()=>{document.querySelector('#more').click();document.querySelector('#more').click()});
  await arrived.promise;ok(await page.locator('#more').isDisabled(),'分页加载期间按钮禁用');
  release.resolve();await finished.promise;await page.waitForFunction(()=>document.querySelectorAll('#events article').length===80);
  const ids=await page.locator('#events article').evaluateAll(nodes=>nodes.map(n=>n.dataset.eventId));
  ok(requests===1&&new Set(ids).size===80,'连续分页仅请求一次且无重复事件');await page.unroute('**/v1/events?**');
 }
 const countLatest=await (await page.request.get(base+'/v1/count-predictions')).json();
 const rankLatest=await (await page.request.get(base+'/v1/predictions')).json();
 await page.locator('#forecast-date').selectOption('__latest_ranking__');
 await page.waitForFunction(day=>document.querySelector('#rank').textContent.includes('排序基准日期：'+day),rankLatest.as_of_date);
 ok((await page.locator('#counts').innerText()).includes(countLatest.as_of_date),'最新排序保留独立的计数日期');
 ok((await page.locator('#rank').innerText()).includes('可能与计数回测日期不同'),'不同预测日期有明确说明');
 for(const query of ['as_of_date=bad','phase=bad','source=CHINA','start=2026-09-01&end=2026-01-01']){
  const response=await page.request.get(base+'/v1/count-predictions?'+query);
  ok(response.status()===400&&Boolean((await response.json()).error),'错误参数明确报错 '+query);
 }
 const unavailable=await (await page.request.get(base+'/v1/count-predictions?as_of_date=2099-01-01')).json();
 ok(unavailable.status==='date_unavailable'&&unavailable.available_dates.length>0,'未生成日期返回可选日期');
 await page.locator('#start').fill('2026-09-01');await page.locator('#end').fill('2026-01-01');
 await page.locator('#filters button:not([type])').click();
 await page.waitForFunction(()=>document.querySelector('#status').textContent.includes('起始日期不能晚于结束日期'));
 checks.push('页面显示具体参数错误');
 await page.locator('#reset').click();await page.waitForLoadState('networkidle');
 await page.waitForFunction(()=>document.querySelectorAll('#events article').length===40);
 ok((await page.locator('#forecast-date option').first().innerText()).includes('最新共同回测日期'),'默认日期名称清楚');
 ok(errors.length===0,'无未处理JavaScript异常');
 const pointer=JSON.parse(await fs.readFile(path.join(root,'03_预测与展示/运行结果/active.json'),'utf8'));
 const dataDirectory=process.env.COURSEWORK_TEST_DATA_DIRECTORY||path.join(root,pointer.data_directory);
 const manifest=JSON.parse(await fs.readFile(path.join(dataDirectory,'..','manifest.json'),'utf8'));
 ok(manifest.version===health.data_version,'浏览器验收与服务数据版本一致');
 const result={passed:true,browser:'Microsoft Edge headless real browser',data_version:health.data_version,checks,unhandled_errors:errors,screenshots:await fs.readdir(out)};
 const active=path.join(dataDirectory,'..','coursework','browser_acceptance.json');
 await fs.writeFile(active,JSON.stringify(result,null,2));
 console.log(JSON.stringify(result));
}catch(error){
 console.error(JSON.stringify({errors,status:await page.locator('#status').textContent(),source:await page.locator('#source').inputValue(),phase:await page.locator('#phase').inputValue(),sample:await page.locator('#events article small').allTextContents()}));
 await page.screenshot({path:path.join(out,'验收调试.png')});throw error;
}finally{await page.waitForLoadState('networkidle').catch(()=>{});await browser.close()}
