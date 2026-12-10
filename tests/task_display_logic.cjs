// Task display: task-local evidence and saved scene; never starts work on a robot.
const {readFileSync} = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const h = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const sandbox = {
  h, encodeURIComponent,
  date: value => value ? String(value) : '—',
  icon: () => '',
  button: (text, action, cls = '', id = '') => `<button data-action="${h(action)}" data-id="${h(id)}">${text}</button>`,
  badge: text => `<span>${h(text)}</span>`,
};
vm.createContext(sandbox);
const source = ['web/task_apps.js', 'web/run_boards.js', 'web/task_display.js'].map(path => readFileSync(path, 'utf8')).join('\n');
const page = vm.runInContext(source + '\n;({tdFacts, tdMarkup})', sandbox);
let checks = 0;
const ok = (condition, message) => { assert.ok(condition, message); checks += 1; };
const same = (actual, expected, message) => {
  assert.deepEqual(JSON.parse(JSON.stringify(actual ?? null)), expected, message); checks += 1;
};
const task = {id:'warehouse', name:'仓库 <script>alert(1)</script>', objective:'巡检 & 返回', robot_id:'robot-1'};
const other = {id:'office', name:'办公室', robot_id:'robot-2'};
const st = {
  projects:[task, other],
  robots:[{id:'robot-1', name:'L2U', status:'disconnected'}, {id:'robot-2', name:'另一台', status:'connected'}],
  applications:[
    {id:'app-1', name:'旧版', created_at:'2026-11-01', steps:[{skill_id:'old'}]},
    {id:'app-2', root_application_id:'app-1', name:'巡检应用', created_at:'2026-12-01', steps:[{skill_id:'patrol'}, {skill_id:'return'}, {skill_id:'patrol'}]},
    {id:'other-app', name:'其他应用', created_at:'2026-12-01', steps:[{skill_id:'unrelated'}]},
  ],
  task_applications:[{project_id:'warehouse', application_id:'app-1'}, {project_id:'office', application_id:'other-app'}],
  skills:[{id:'patrol', name:'巡检'}, {id:'return', name:'返回'}],
  evaluations:[], deployments:[], agent_sessions:[], jobs:[], models:[], datasets:[],
  operations:[
    {id:'old-pass', kind:'onsite', robot_id:'robot-1', application_id:'app-1', status:'succeeded', simulated:true, created_at:'2026-12-01T10:00:00Z'},
    {id:'latest-fail', kind:'onsite', robot_id:'robot-1', application_id:'app-2', status:'failed', simulated:true, created_at:'2026-12-02T10:00:00Z'},
    {id:'install', kind:'skill_install', robot_id:'robot-1', status:'succeeded', created_at:'2026-12-03T10:00:00Z'},
    {id:'stop', kind:'stop', robot_id:'robot-1', status:'succeeded', created_at:'2026-12-04T10:00:00Z'},
    {id:'foreign', kind:'start', robot_id:'robot-2', application_id:'other-app', status:'succeeded', created_at:'2026-12-05T10:00:00Z'},
  ],
};
const summaries = [
  {operation_id:'old-pass', state:'final', run_status:'succeeded', duration_s:76.4, distance_m:42.41, samples:76},
  {operation_id:'latest-fail', state:'final', run_status:'failed', duration_s:12.5, distance_m:3.25, samples:12},
];
const stale = {scene_id:'stale-scene', stale:true, preview:true};
const plain = {scene_id:'plain-scene', preview:false};
const preview = {scene_id:'warehouse-scene', preview:true, lines:['地面', '货架'], summary:'已有仓库'};
const simView = {task:{id:'warehouse'}, robot:{id:'sim-1'}, skills:[
  {id:'old', environment:stale}, {id:'return', environment:plain}, {id:'patrol', environment:preview},
]};
const facts = page.tdFacts(st, task, simView, summaries);
same(facts.apps.map(a => a.id), ['app-2'], 'bound application resolves to newest version');
same(facts.skills.map(s => typeof s === 'string' ? s : s.id), ['patrol', 'return'], 'only used skills, deduplicated');
same(facts.entries.map(e => e.id), ['latest-fail','old-pass'], 'task-local execution evidence excludes installs, stops, other tasks');
same(facts.latest.id, 'latest-fail', 'latest failure is never hidden behind older success');
same(facts.latest.status.key, 'fail', 'failed status retained');
same(facts.latest.distance_m, 3.25, 'metric comes from latest record');
same(facts.robot.id, 'robot-1', 'explicit task robot wins over sim robot and connected account robots');
same(facts.environment.scene_id, 'warehouse-scene', 'prefer non-stale saved preview');
same(page.tdFacts(st, task, {...simView, skills:[{id:'a', environment:stale}, {id:'b', environment:plain}]}, []).environment.scene_id,
  'plain-scene', 'fallback to valid environment without preview');
same(page.tdFacts(st, task, {...simView, skills:[{id:'a', environment:stale}]}, []).environment, null, 'stale environment is not displayed');
const noRobotTask = {id:'empty', name:'空任务'};
const emptyState = {...st, projects:[noRobotTask], task_applications:[], operations:[]};
const emptyFacts = page.tdFacts(emptyState, noRobotTask, null, []);
same(emptyFacts.apps, [], 'no bound applications means no account-wide fallback');
same(emptyFacts.skills, [], 'no invented skills');
same(emptyFacts.latest, null, 'no invented run');
same(emptyFacts.robot, null, 'no arbitrary account robot');
same(emptyFacts.environment, null, 'no invented warehouse');
const simulated = page.tdFacts({...emptyState, robots:[...st.robots, {id:'sim-1', name:'仿真狗'}]}, noRobotTask, {...simView, task:{id:'empty'}}, []);
same(simulated.robot.id, 'sim-1', 'saved task simulation robot is a valid fallback');
const mismatched = page.tdFacts(emptyState, noRobotTask, simView, []);
same(mismatched.environment, null, 'late response from another task cannot show its environment');
same(mismatched.robot, null, 'late response from another task cannot show its robot');
const before = JSON.stringify({st, task, simView, summaries});
const markup = page.tdMarkup(st, task, simView, summaries, {});
ok(markup.includes('仓库 &lt;script&gt;alert(1)&lt;/script&gt;'), 'task name escaped');
ok(!markup.includes('<script>alert(1)</script>'), 'task text cannot create markup');
ok(markup.includes('/api/sim/mujoco/preview?id=warehouse-scene'), 'saved preview is requested');
ok(markup.includes('仿真'), 'simulation evidence labelled');
ok(/历史|最近|已保存/.test(markup), 'stored evidence identified as such');
ok(markup.includes('3.25') && !markup.includes('42.41'), 'headline metrics reflect latest failure, not old success');
ok(!/data-action="(?:onsite-start|skill-run|tsim-enter|deploy-start|engine-work)"/.test(markup), 'view has no robot action controls');
const emptyMarkup = page.tdMarkup(emptyState, noRobotTask, null, [], {});
ok(/没有|暂无|未/.test(emptyMarkup), 'empty task explains unavailable data');
ok(!emptyMarkup.includes('42.41') && !emptyMarkup.includes('76.4'), 'no demonstration metrics in empty task');
const errorMarkup = page.tdMarkup(st, task, null, [], {error:'读取失败 <img src=x onerror=alert(1)>'});
ok(errorMarkup.includes('读取失败') && !errorMarkup.includes('<img src=x onerror='), 'load error displayed and escaped');
const noTaskMarkup = page.tdMarkup({...st, projects:[]}, null, null, [], {});
ok(/任务/.test(noTaskMarkup), 'no task has an intelligible empty state');
same(JSON.stringify({st, task, simView, summaries}), before, 'facts and rendering do not mutate input');
console.log(`task display logic: ${checks} checks passed`);
