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
let authenticated = true, fail = false, hold = false, delayed = null, clipAsked = 0, clipFails = false, sentWhole = 0, retried = 0;
// Issue #107: a replay clip of six pictures (one small real picture, sent for each of them).
const PICTURE = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPj/HwADBwIAMCbHYQAAAABJRU5ErkJggg==', 'base64');
const CLIP = {id:'0123456789abcdef0123', run_id:'patrol-run', operation_id:'patrol-op', scene_id:'warehouse-scene', simulated:true};
const clipWhole = {...CLIP, state:'ready', frames:6, fps:24, size:[1080,1920], speed:2.12, run_seconds:76.4, renderer:'fixture', fovy:45,
  views:Array.from({length:6}, () => [0,-6,3,0,0.8944,-0.4472,0,0.4472,0.8944]), robot:Array.from({length:6}, (_, i) => [i*0.2-0.5,0,0]),
  robot_height:0.4, route:[[-0.5,0],[0.5,0],[0.5,1]], places:[{name:'充电桩',x:-0.5,y:0},{name:'会议室',x:0.5,y:1}]};
function clipAnswer(body) {
  if (body.project_id !== task.id) return {state:'none', reason:'这个任务还没有保存仿真环境：测试夹具'};
  if (body.retry) retried += 1;
  if (clipFails) return {...CLIP, state:'failed', done:0, total:0, error:'回放画面没有画出来：测试渲染失败'};
  clipAsked += 1;
  if (clipAsked === 1) return {...CLIP, state:'rendering', done:2, total:6, error:''};
  if (body.have === CLIP.id) return {...CLIP, state:'ready', same:true};
  sentWhole += 1;
  return clipWhole;
}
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
    if (url.pathname === '/api/task-display/clip') {
      let body='';req.on('data', chunk => body += chunk);req.on('end', () => authenticated ? json(res,clipAnswer(JSON.parse(body))) : json(res,{error:'signed out'},401));return;
    }
    if (url.pathname === '/api/task-display/frame') {
      const n=Number(url.searchParams.get('n'));
      if (url.searchParams.get('clip')!==CLIP.id || !(n>=0 && n<6)) return json(res,{error:'没有这一帧画面'},404);
      res.writeHead(200,{'Content-Type':'image/jpeg'});return res.end(PICTURE);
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
    check(await page.locator('#main h1').innerText()==='任务大屏','the page is titled as the sidebar calls it');
    check(await page.locator('.td-task b').innerText()===task.name,'the task on display is named');
    // The clip is drawn in the background first, then played picture by picture.
    await page.locator('.td-picture[data-ready="true"]').waitFor();
    check(calls.filter(p=>p==='/api/task-display/clip').length>=2,'the page asked again while the clip was being drawn');
    check((await page.locator('.td-badge').innerText()).replace(/\s+/g,' ').includes('历史仿真回放'),'the picture is labelled a replay');
    check((await page.locator('.td-badge').innerText()).includes('非实时画面'),'and not a live picture');
    await page.waitForFunction(()=>tdc.shown>=2);
    check(await page.evaluate(()=>tdc.bitmaps.size<=TDC_AHEAD),'pictures already shown are let go');
    check(await page.evaluate(()=>{const c=document.querySelector('.td-frame');return c.width===1920&&c.height===1080&&c.getContext('2d').getImageData(5,5,1,1).data[3]===255;}),'a picture was drawn on the stage');
    check(await page.evaluate(()=>{const c=document.querySelector('.td-hud');const d=c.getContext('2d').getImageData(0,0,c.width,c.height).data;for(let i=3;i<d.length;i+=4003)if(d[i])return true;return false;}),'the route and the robot are marked on it');
    check(await page.evaluate(()=>tdState.cycling),'the display loops on its own from the start');
    await page.getByRole('button',{name:'暂停循环',exact:true}).click();
    check(await page.evaluate(()=>!tdState.cycling),'the loop can be paused');
    await page.evaluate(()=>{tdActAt=performance.now()-600000;});
    await page.waitForTimeout(300);
    check(await page.evaluate(()=>tdState.act===0),'a paused display stays on its act');
    await page.locator('[data-td-phase="3"]').click();
    check(await page.locator('.td-display').getAttribute('data-act')==='3','an act can be chosen by hand');
    check((await page.locator('.td-panel-verify').innerText()).includes('42.4'),'the verify act shows the replayed run');
    check(await page.locator('.td-panel-verify').isVisible()&&!await page.locator('.td-panel-system').isVisible(),'only the chosen act is on the stage');
    await page.keyboard.press('ArrowRight');
    check(await page.evaluate(()=>tdState.act===4),'arrow keys step through the acts');
    await page.getByRole('button',{name:'自动循环',exact:true}).click();
    await page.evaluate(()=>{tdActSpent=600000;});
    await page.waitForFunction(()=>tdState.act===5);
    await page.evaluate(()=>{tdActSpent=600000;});
    await page.waitForFunction(()=>tdState.act===0);
    check(true,'after the last act the loop begins again');
    await page.getByRole('button',{name:'暂停循环',exact:true}).click();
    // The picture is one node: reading the account's data again must not restart the clip.
    await page.evaluate(()=>{window.__picture=document.querySelector('.td-picture');window.__clock=tdc.clock;});
    await page.evaluate(()=>refresh(true));await waitSnapshot();
    await page.evaluate(()=>tdLoad());await waitSnapshot();
    await page.waitForFunction(()=>tdc.clock>window.__clock);
    check(await page.evaluate(()=>document.querySelector('.td-picture')===window.__picture&&document.querySelectorAll('.td-picture').length===1),'the picture survives a redraw');
    check(calls.filter(p=>p==='/api/task-display/frame').length>0&&sentWhole===1,'a clip that is playing is not sent a second time');
    for (const width of [375,768,1440,1920]) {
      await page.setViewportSize({width,height:1080});
      const overflow=await page.evaluate(()=>({root:document.documentElement.scrollWidth-document.documentElement.clientWidth,main:document.querySelector('#main').scrollWidth-document.querySelector('#main').clientWidth}));
      check(overflow.root<=1 && overflow.main<=1,`no horizontal overflow ${width}: ${JSON.stringify(overflow)}`);
      await page.screenshot({path:path.join(out,`display-${engine.name()}-${width}.png`),fullPage:true});
    }
    await page.evaluate(()=>{window.__tdNativeFullscreen=document.documentElement.requestFullscreen;document.documentElement.requestFullscreen=()=>Promise.reject(Error('test denied'));});
    await page.getByRole('button',{name:'全屏展示',exact:true}).click();
    check(await page.locator('body').evaluate(el=>el.classList.contains('td-present')),'fallback presentation mode');
    check(await page.evaluate(()=>tdState.cycling),'presenting starts the loop');
    await page.locator('#toast').evaluate(el=>el.classList.remove('show'));
    for (const size of [{width:1920,height:1080},{width:3840,height:2160},{width:1440,height:900}]) {
      await page.setViewportSize(size);
      const fit=await page.evaluate(()=>{const box=s=>document.querySelector(s).getBoundingClientRect();const d=box('.td-display'),r=box('.td-rail'),c=box('.td-caption');
        return {fills:d.width===innerWidth&&d.height===innerHeight,rail:r.bottom<=innerHeight+1&&r.right<=innerWidth+1,caption:c.bottom<r.top,font:parseFloat(getComputedStyle(document.querySelector('.td-root')).fontSize)};});
      check(fit.fills&&fit.rail&&fit.caption,`presentation fills the screen ${size.width}: ${JSON.stringify(fit)}`);
      check(Math.abs(fit.font-size.width*0.0084)<0.6,`type follows the screen's width ${size.width}: ${fit.font}`);
      await page.screenshot({path:path.join(out,`display-${engine.name()}-presentation-${size.width}.png`)});
    }
    await page.setViewportSize({width:1920,height:1080});
    await page.keyboard.press('Escape');
    check(!await page.locator('body').evaluate(el=>el.classList.contains('td-present')),'Escape exits presentation');
    await page.evaluate(()=>{document.documentElement.requestFullscreen=window.__tdNativeFullscreen;});
    if (engine.name()==='chromium') {
      await page.getByRole('button',{name:'全屏展示',exact:true}).click();
      await page.waitForFunction(()=>Boolean(document.fullscreenElement));
      await page.evaluate(()=>{location.hash='task';});
      await page.waitForFunction(()=>current==='task'&&!document.fullscreenElement);
      check(true,'native fullscreen exited on navigation');
      check(await page.evaluate(()=>!tdc.running&&tdc.bitmaps.size===0),'the clip stops and lets its pictures go when the page is left');
      await page.getByRole('button',{name:'大屏查看',exact:true}).click();await waitSnapshot();
      check(await page.locator('.td-task b').innerText()===task.name,'task entry selected corresponding task');
    }
    hold=true;
    await page.locator('[data-td-task]').focus();
    await page.evaluate(()=>{void tdLoad();});
    await page.waitForFunction(()=>tdState.loading);
    if(delayed) delayed();hold=false;
    await waitSnapshot();
    await page.locator('[data-td-task]').blur();
    await page.waitForFunction(()=>!document.querySelector('[data-td-control="refresh"]')?.disabled);
    check(!(await page.locator('[data-td-control="refresh"]').isDisabled()),'refresh completion redraws after task picker blur');
    await page.locator('[data-td-task]').selectOption(empty.id);await waitSnapshot();
    await page.waitForFunction(()=>tdState.clip?.state==='none');
    check(!(await page.locator('.td-display').innerText()).includes('42.4'),'task switch clears old metrics');
    check((await page.locator('.td-stage .td-wait').innerText()).includes('还没有保存仿真环境'),'a task without a picture says what is missing');
    check(await page.locator('.td-badge').count()===0&&await page.evaluate(()=>tdc.clip===null),'and plays nothing');
    await page.reload();await waitSnapshot();
    check(await page.locator('.td-task b').innerText()===empty.name,'task choice survives reload');
    hold=true;
    await page.locator('[data-td-task]').selectOption(task.id);
    await page.waitForFunction(()=>tdState.loading);
    await page.locator('[data-td-task]').selectOption(empty.id);await waitSnapshot();
    if (delayed) delayed();hold=false;
    check(await page.locator('.td-task b').innerText()===empty.name,'late response does not overwrite selection');
    fail=true;await page.getByRole('button',{name:'刷新',exact:true}).click();
    await page.getByRole('alert').filter({hasText:'测试读取失败'}).waitFor();
    check(await page.locator('.td-error').isVisible(),'error shown');fail=false;
    await page.getByRole('button',{name:'刷新',exact:true}).click();await waitSnapshot();
    await page.getByRole('button',{name:'全屏展示',exact:true}).click();
    await page.evaluate(()=>{location.hash='task';});
    await page.waitForFunction(()=>current==='task');
    check(!await page.locator('body').evaluate(el=>el.classList.contains('td-present')||el.classList.contains('td-page')),'route exit cleans presentation');
    await page.getByRole('button',{name:'大屏查看',exact:true}).click();await waitSnapshot();
    // A clip that could not be drawn says why and is tried again when asked.
    clipFails=true;
    await page.locator('[data-td-task]').selectOption(task.id);await waitSnapshot();
    await page.getByRole('alert').filter({hasText:'回放画面没有画出来'}).waitFor();
    check((await page.locator('.td-stage .td-wait').innerText()).includes('测试渲染失败'),'a failed clip says why');
    clipFails=false;
    await page.getByRole('button',{name:'再试一次',exact:true}).click();
    await page.locator('.td-picture[data-ready="true"]').waitFor();
    check(retried===1,'trying again was asked of the backend once');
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
    check(await page.evaluate(()=>tdState.key===''&&tdc.clip===null&&!tdc.running),'logout clears snapshot key and the clip');
    fs.writeFileSync(path.join(out,'requests.json'),JSON.stringify(network,null,2));
    const forbidden=calls.filter(p=>p!=='/api/robots/safety' && /\/api\/(?:task-sim\/|runs\/|sims\/|robots\/|skills\/run|onsite\/)/.test(p));
    check(forbidden.length===0,`no device/simulator endpoints: ${forbidden}`);
    check(errors.length===0,`no page errors: ${errors.join('; ')}`);
    if (engine.name()==='chromium') {
      const coverage=await page.coverage.stopJSCoverage();
      const merged=new Map();
      for(const e of coverage.filter(e=>/task_display(?:_page|_clip)?\.js$/.test(e.url))) {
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
