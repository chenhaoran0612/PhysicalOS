// Isolated E2E: actual application assets, fixture API data, no robot/cloud access.
// BRAIN_PLAYWRIGHT_MODULE=/path/to/playwright node tests/task_display_browser.cjs
// Optional TD_PREVIEW_FILE supplies a local saved preview (only for visual review).
const fs = require('node:fs');
const path = require('node:path');
const http = require('node:http');
const assert = require('node:assert/strict');
const {chromium, webkit} = require(process.env.BRAIN_PLAYWRIGHT_MODULE || 'playwright');
const root = path.resolve(__dirname, '..');
const out = path.join(root, 'artifacts/task-display');
const arrays = ['projects','robots','services','models','datasets','skills','applications','jobs','evaluations','deployments','operations','events','agents','scenes','model_deployments','catalog','model_catalog','agent_models','device_connections','agent_sessions','robot_inventories','agent_skills','agent_mcp_servers','engineering_workflows','workflow_runs','task_applications'];
const user = {id:'display-account', name:'大屏测试', email:'display@example.test'};
const task = {id:'warehouse', name:'仓库巡检 · 测试任务', objective:'检查通道并返回起点。所有数据为隔离测试夹具。', robot_id:'l2u', created_at:'2026-12-01T10:00:00Z'};
const empty = {id:'empty', name:'待配置任务', objective:'尚未配置任何能力', created_at:'2026-12-02T10:00:00Z'};
const robot = {id:'l2u', name:'L2U 仿真机器人', family:'quadruped', status:'disconnected', product:{vendor:'智身科技',model:'钢镚 L2-U'}, sim:{kind:'mujoco'}, manifest:{capabilities:[]}, project_id:'robot-home'};
const app = {id:'patrol-app', name:'往返巡检', version:'1.0', digest:'fixture', product:robot.product, created_at:'2026-12-01T10:00:00Z', steps:[{skill_id:'patrol',entrypoint:'patrol_places'}]};
const operation = {id:'patrol-op', kind:'onsite', status:'succeeded', robot_id:'l2u', application_id:app.id, simulated:true, created_at:'2026-12-02T10:00:00Z'};
const fixture = {...Object.fromEntries(arrays.map(k => [k,[]])), user, robot_home:'robot-home', families:{quadruped:'四足机器人'}, projects:[task,empty], robots:[robot], applications:[app], skills:[{id:'patrol',name:'巡检',entrypoint:'patrol_places'}], task_applications:[{project_id:task.id,application_id:app.id}], operations:[operation]};
const snapshot = {task,robot:{id:robot.id,name:robot.name,simulated:true},skills:[{id:'patrol_places',title:'巡检',environment:{scene_id:'warehouse-scene',preview:true,summary:'五排货架、装卸区和夹层办公室。测试夹具。',item_count:273,built_at:'2026-12-01T10:00:00Z'}}], operation_ids:[operation.id],summaries:[{operation_id:operation.id,state:'final',run_status:'succeeded',duration_s:76.4,distance_m:42.41,samples:76}],updated_at:'2026-12-08T10:00:00Z'};
let authenticated = true, fail = false, hold = false, delayed = null;
const calls = [];
const json = (res, data, status=200) => {res.writeHead(status,{'Content-Type':'application/json'});res.end(JSON.stringify(data));};
const server = http.createServer((req,res) => {
  const url = new URL(req.url, 'http://localhost');
  if (url.pathname.startsWith('/api/')) {
    calls.push(url.pathname);
    if (url.pathname === '/api/me') return json(res,{user:authenticated?user:null});
    if (url.pathname === '/api/state') return authenticated ? json(res,fixture) : json(res,{error:'signed out'},401);
    if (url.pathname === '/api/logout') { authenticated=false; return json(res,{}); }
    if (url.pathname === '/api/task-display/view') {
      let body='';req.on('data', chunk => body += chunk);req.on('end', () => {
        if (!authenticated) return json(res,{error:'signed out'},401);
        if (fail) return json(res,{error:'测试读取失败'},503);
        const id=JSON.parse(body).project_id;
        const answer=id === task.id ? snapshot : {task:empty,skills:[],summaries:[],operation_ids:[],updated_at:snapshot.updated_at};
        if (hold && id===task.id) delayed=()=>json(res,answer); else json(res,answer);
      });return;
    }
    if (url.pathname==='/api/sim/mujoco/preview') {
      if (process.env.TD_PREVIEW_FILE) {res.writeHead(200,{'Content-Type':'image/png'});return res.end(fs.readFileSync(process.env.TD_PREVIEW_FILE));}
      res.writeHead(200,{'Content-Type':'image/svg+xml'});return res.end('<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="720"><rect width="1280" height="720" fill="#27382e"/><text x="80" y="360" font-size="40" fill="#b4d7bd">Saved scene test fixture</text></svg>');
    }
    return json(res,{});
  }
  const name = url.pathname==='/' ? 'index.html' : decodeURIComponent(url.pathname.slice(1));
  const file=path.resolve(root,'web',name);
  if (!file.startsWith(path.join(root,'web')+path.sep) || !fs.existsSync(file)) {res.writeHead(404);return res.end();}
  const type={'.js':'text/javascript','.css':'text/css','.html':'text/html','.webp':'image/webp','.svg':'image/svg+xml'}[path.extname(file)] || 'application/octet-stream';
  res.writeHead(200,{'Content-Type':type});res.end(fs.readFileSync(file));
});
(async()=>{
  fs.mkdirSync(out,{recursive:true});
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
  const engine=process.env.BRAIN_BROWSER==='webkit'?webkit:chromium;
  const browser=await engine.launch(process.env.BRAIN_WEBKIT_PATH && engine.name()==='webkit' ? {executablePath:process.env.BRAIN_WEBKIT_PATH} : {});
  const context=await browser.newContext({viewport:{width:1920,height:1080},reducedMotion:'reduce'});
  await context.tracing.start({screenshots:true,snapshots:true});
  const page=await context.newPage(),errors=[],network=[];
  page.setDefaultTimeout(15000);page.setDefaultNavigationTimeout(20000);
  page.on('request',r=>{if(r.url().includes('/api/')) network.push({path:new URL(r.url()).pathname,route:page.url().split('#')[1]});});
  if (engine.name()==='chromium') await page.coverage.startJSCoverage({resetOnNavigation:false});
  page.on('pageerror',error=>errors.push(error.message));
  let checks=0;const check=(value,message)=>{assert.ok(value,message);checks++;};
  const waitSnapshot=()=>page.waitForFunction(()=>!tdState.loading&&tdState.snapshot?.task?.id===projectId);
  try {
    await page.goto(`http://127.0.0.1:${server.address().port}/#task-display`);
    await waitSnapshot();
    check(await page.getByRole('link',{name:'任务大屏',exact:true}).count()===1,'sidebar entry');
    check((await page.locator('.td-metrics').innerText()).includes('42.41'),'real fixture metrics');
    check((await page.locator('.td-evidence').innerText()).includes('历史仿真记录'),'historical simulation label');
    await page.locator('.td-back').click();
    await page.getByRole('button',{name:'大屏查看',exact:true}).click();
    await waitSnapshot();
    check(await page.locator('.td-display h1').innerText()===task.name,'task entry selected corresponding task');
    for (const width of [375,768,1440,1920]) {
      await page.setViewportSize({width,height:1080});
      const overflow=await page.evaluate(()=>({root:document.documentElement.scrollWidth-document.documentElement.clientWidth,main:document.querySelector('#main').scrollWidth-document.querySelector('#main').clientWidth}));
      check(overflow.root<=1 && overflow.main<=1,`no horizontal overflow ${width}: ${JSON.stringify(overflow)}`);
      await page.screenshot({path:path.join(out,`display-${engine.name()}-${width}.png`),fullPage:true});
    }
    await page.locator('[data-td-phase="2"]').click();
    check(await page.locator('.td-display').getAttribute('data-phase')==='2','phase selection');
    await page.getByRole('button',{name:'自动轮播',exact:true}).click();
    await page.evaluate(()=>{tdRotatedAt=Date.now()-10000;});
    await page.waitForFunction(()=>tdState.phase===3);
    await page.getByRole('button',{name:'暂停轮播',exact:true}).click();
    check(await page.evaluate(()=>!tdState.cycling),'pause rotation');
    await page.evaluate(()=>{window.__tdNativeFullscreen=document.documentElement.requestFullscreen;document.documentElement.requestFullscreen=()=>Promise.reject(Error('test denied'));});
    await page.getByRole('button',{name:'沉浸展示',exact:true}).click();
    check(await page.locator('body').evaluate(el=>el.classList.contains('td-present')),'fallback presentation mode');
    await page.locator('[data-td-phase="0"]').click();
    await page.locator('#toast').evaluate(el=>el.classList.remove('show'));
    await page.screenshot({path:path.join(out,`display-${engine.name()}-presentation.png`),fullPage:true});
    for (const size of [{width:1920,height:1080},{width:1440,height:900}]) {
      await page.setViewportSize(size);
      check(await page.locator('.td-footer').evaluate(el=>el.getBoundingClientRect().bottom<=innerHeight+1),`presentation footer visible ${size.width}`);
    }
    await page.setViewportSize({width:1920,height:1080});
    await page.keyboard.press('Escape');
    check(!await page.locator('body').evaluate(el=>el.classList.contains('td-present')),'Escape exits presentation');
    await page.evaluate(()=>{document.documentElement.requestFullscreen=window.__tdNativeFullscreen;});
    if (engine.name()==='chromium') {
      await page.getByRole('button',{name:'沉浸展示',exact:true}).click();
      await page.waitForFunction(()=>Boolean(document.fullscreenElement));
      await page.locator('.td-back').click();
      await page.waitForFunction(()=>current==='task'&&!document.fullscreenElement);
      check(true,'native fullscreen exited on navigation');
      await page.getByRole('button',{name:'大屏查看',exact:true}).click();await waitSnapshot();
    }
    hold=true;
    await page.locator('[data-td-task]').focus();
    await page.evaluate(()=>{void tdLoad();});
    await page.waitForFunction(()=>tdState.loading);
    if(delayed) delayed();hold=false;
    await waitSnapshot();
    await page.locator('[data-td-task]').blur();
    await page.waitForFunction(()=>!document.querySelector('.td-loading-label'));
    check(!(await page.locator('[data-td-control="refresh"]').isDisabled()),'refresh completion redraws after task picker blur');
    await page.locator('[data-td-task]').selectOption(empty.id);await waitSnapshot();
    check(!(await page.locator('.td-display').innerText()).includes('42.41'),'task switch clears old metrics');
    check(await page.locator('.td-scene-empty').isVisible(),'empty scene');
    await page.reload();await waitSnapshot();
    check(await page.locator('.td-display h1').innerText()===empty.name,'task choice survives reload');
    hold=true;
    await page.locator('[data-td-task]').selectOption(task.id);
    await page.waitForFunction(()=>tdState.loading);
    await page.locator('[data-td-task]').selectOption(empty.id);await waitSnapshot();
    if (delayed) delayed();hold=false;
    check(await page.locator('.td-display h1').innerText()===empty.name,'late response does not overwrite selection');
    fail=true;await page.getByRole('button',{name:'刷新',exact:true}).click();
    await page.getByRole('alert').filter({hasText:'测试读取失败'}).waitFor();
    check(await page.locator('.td-error').isVisible(),'error shown');fail=false;
    await page.getByRole('button',{name:'刷新',exact:true}).click();await waitSnapshot();
    await page.getByRole('button',{name:'沉浸展示',exact:true}).click();
    await page.locator('.td-back').click();
    await page.waitForFunction(()=>current==='task');
    check(!await page.locator('body').evaluate(el=>el.classList.contains('td-present')||el.classList.contains('td-page')),'route exit cleans presentation');
    await page.getByRole('button',{name:'大屏查看',exact:true}).click();await waitSnapshot();
    await page.locator('[data-td-task]').selectOption(task.id);await waitSnapshot();
    await page.locator('.td-scene-image').evaluate(img=>{img.src='/missing-preview.png';});
    await page.locator('.td-image-error').waitFor();
    check(await page.locator('.td-image-error').isVisible(),'failed preview has explicit error');
    const savedProjects=fixture.projects;fixture.projects=[];
    await page.evaluate(()=>refresh(true));
    await page.locator('.td-empty').waitFor();
    check((await page.locator('.td-empty').innerText()).includes('还没有可展示的任务'),'account without tasks empty state');
    fixture.projects=savedProjects;
    await page.evaluate(()=>refresh(true));await waitSnapshot();
    authenticated=false;
    await page.evaluate(()=>refresh(true));
    await page.waitForFunction(()=>!state.user && tdState.snapshot===null);
    check(!await page.locator('body').evaluate(el=>el.classList.contains('td-present')),'logout cleans presentation');
    check(await page.evaluate(()=>tdState.key===''),'logout clears snapshot key');
    fs.writeFileSync(path.join(out,'requests.json'),JSON.stringify(network,null,2));
    const forbidden=calls.filter(p=>p!=='/api/robots/safety' && /\/api\/(?:task-sim\/|runs\/|sims\/|robots\/|skills\/run|onsite\/)/.test(p));
    check(forbidden.length===0,`no device/simulator endpoints: ${forbidden}`);
    check(errors.length===0,`no page errors: ${errors.join('; ')}`);
    if (engine.name()==='chromium') {
      const coverage=await page.coverage.stopJSCoverage();
      const merged=new Map();
      for(const e of coverage.filter(e=>/task_display(?:_page)?\.js$/.test(e.url))) {
        const source=e.text||e.source||'';
        const covered=new Uint8Array(source.length);
        const ranges=e.ranges||e.functions.flatMap(f=>f.ranges).sort((a,b)=>(b.endOffset-b.startOffset)-(a.endOffset-a.startOffset));
        for(const r of ranges) covered.fill(r.count===0?0:1,r.start??r.startOffset,r.end??r.endOffset);
        const previous=merged.get(e.url)||new Uint8Array(source.length);
        for(let i=0;i<covered.length;i++) previous[i]=previous[i]||covered[i];
        merged.set(e.url,previous);
      }
      const results=[...merged].map(([url,covered])=>({url,used:covered.reduce((n,v)=>n+v,0),total:covered.length}));
      const totals=results.reduce((a,e)=>({used:a.used+e.used,total:a.total+e.total}),{used:0,total:0});
      fs.writeFileSync(path.join(out,'coverage.json'),JSON.stringify({files:results,percent:100*totals.used/totals.total},null,2));
      console.log('JS coverage', (100*totals.used/totals.total).toFixed(1)+'%');
    }
    console.log(`task display browser (${engine.name()}): ${checks} checks passed`);
  } catch(error) {
    await page.screenshot({path:path.join(out,`display-${engine.name()}-failure.png`),fullPage:true});
    console.error('page errors:',errors);throw error;
  } finally {
    await context.tracing.stop({path:path.join(out,`display-${engine.name()}-trace.zip`)});
    await browser.close();server.close();
  }
})().catch(error=>{console.error(error);server.close();process.exitCode=1;});
