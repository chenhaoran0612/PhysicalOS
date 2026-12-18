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
const source = ['web/task_apps.js', 'web/run_boards.js', 'web/task_display.js', 'web/task_display_clip.js'].map(path => readFileSync(path, 'utf8')).join('\n');
const page = vm.runInContext(source + '\n;({tdFacts, tdMarkup, tdStats, TD_ACTS, tdcProject, tdcFrameAt, tdcWanted, tdcUsable})', sandbox);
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
ok(markup.includes('3.3') && !markup.includes('42.4'), 'headline metrics reflect latest failure, not old success');
ok(!/data-action="(?:onsite-start|skill-run|tsim-enter|deploy-start|engine-work)"/.test(markup), 'view has no robot action controls');
const emptyMarkup = page.tdMarkup(emptyState, noRobotTask, null, [], {});
ok(/没有|暂无|未/.test(emptyMarkup), 'empty task explains unavailable data');
ok(!emptyMarkup.includes('42.41') && !emptyMarkup.includes('76.4'), 'no demonstration metrics in empty task');
const errorMarkup = page.tdMarkup(st, task, null, [], {error:'读取失败 <img src=x onerror=alert(1)>'});
ok(errorMarkup.includes('读取失败') && !errorMarkup.includes('<img src=x onerror='), 'load error displayed and escaped');
const noTaskMarkup = page.tdMarkup({...st, projects:[]}, null, null, [], {});
ok(/任务/.test(noTaskMarkup), 'no task has an intelligible empty state');
same(JSON.stringify({st, task, simView, summaries}), before, 'facts and rendering do not mutate input');
// ---- issue #107: six acts, the replay clip and what is marked on it
same(page.TD_ACTS.length, 6, 'the loop has six acts');
ok(page.TD_ACTS.every(act => act.title && act.label && act.seconds >= 8), 'every act has a caption and stays long enough to be read');
ok(page.TD_ACTS.reduce((sum, act) => sum + act.seconds, 0) <= 120, 'one loop is not longer than two minutes');
ok(markup.includes('AgentOS'), 'the product is called by its name');   // old names: tests/test_product_name.py
for (const place of ['工作台', '云端平台', '机器人端']) ok(markup.includes(place), `the system is shown as ${place}`);
ok(page.TD_ACTS.every((act, index) => markup.includes(`data-td-phase="${index}"`)), 'every act can be chosen by hand');
ok(markup.includes('data-td-stage') && !markup.includes('<canvas'), 'the picture is mounted by the page script, not drawn again as markup');
const stats = page.tdStats(facts, st, task);
same([stats.runs, stats.sim, stats.real, stats.simPassed], [2, 2, 0, 1], 'runs are counted by where they ran and how they ended');
ok(markup.includes('还没有真机执行记录'), 'no run on a real robot is said, not hidden');
const clip = {state: 'ready', id: '0123456789abcdef0123', operation_id: 'old-pass', simulated: true, speed: 2.12, frames: 2, fps: 24,
  size: [1080, 1920], views: [[0, -5, 2, 0, 1, 0, 0, 0, 1], [0, -5, 2, 0, 1, 0, 0, 0, 1]]};
const replaying = page.tdMarkup(st, task, simView, summaries, {clip});
ok(replaying.includes('历史仿真回放') && replaying.includes('非实时画面') && replaying.includes('2.1 倍速'), 'a replay is called a replay, with its speed');
ok(replaying.includes('画面回放的这次运行') && replaying.includes('42.4') && replaying.includes('1 分 16 秒'), 'the verify act shows the run that is on the picture');
ok(!replaying.includes('/api/sim/mujoco/preview'), 'no still picture is asked for under a playing clip');
const drawing = page.tdMarkup(st, task, simView, summaries, {clip: {state: 'rendering', done: 30, total: 120}});
ok(drawing.includes('正在准备回放画面') && drawing.includes('25%'), 'a clip being drawn says so and how far it is');
const broken = page.tdMarkup(st, task, simView, summaries, {clip: {state: 'failed', error: '画不出 <b>来</b>'}});
ok(broken.includes('data-td-control="retry"') && broken.includes('画不出 &lt;b&gt;') && !broken.includes('<b>来</b>'), 'a clip that failed says why, escaped, and can be tried again');
const without = page.tdMarkup(st, task, simView, summaries, {clip: {state: 'none', reason: '还没有仿真运行记录'}});
ok(without.includes('还没有仿真运行记录') && without.includes('/api/sim/mujoco/preview?id=warehouse-scene'), 'without a clip the saved still is shown with the reason');
ok(!/历史仿真回放/.test(without), 'no replay badge without a replay');
// the sums of the player: the same numbers as tests/test_task_display_clip.py PictureTests
const view = [0, -5, 2, 0, 1, 0, 0, 0, 1];
const middle = page.tdcProject(view, 45, 16 / 9, [0, 3, 2]);
ok(Math.abs(middle[0] - 0.5) < 1e-9 && Math.abs(middle[1] - 0.5) < 1e-9, 'what the camera looks at is in the middle');
const side = page.tdcProject(view, 45, 16 / 9, [1, 0, 3]);
ok(Math.abs(side[0] - 0.6358) < 1e-4 && Math.abs(side[1] - 0.2586) < 1e-4, 'the page projects a point as the renderer does');
same(page.tdcProject(view, 45, 16 / 9, [0, -9, 2]), null, 'behind the camera is nowhere');
same([page.tdcFrameAt(0, 24, 864), page.tdcFrameAt(1000, 24, 864), page.tdcFrameAt(36000, 24, 864), page.tdcFrameAt(-5, 24, 864), page.tdcFrameAt(50, 24, 0)],
  [0, 24, 0, 0, 0], 'the clip loops and never asks for a picture it does not have');
same(page.tdcWanted(862, 864, 4), [862, 863, 0, 1], 'pictures are fetched ahead across the loop');
same(page.tdcWanted(0, 3, 16), [0, 1, 2], 'a short clip is not fetched twice over');
ok(page.tdcUsable(clip), 'a finished clip can be played');
for (const bad of [null, {...clip, state: 'rendering'}, {...clip, id: '../x'}, {...clip, views: [clip.views[0]]}, {...clip, frames: 0}, {...clip, size: [0, 0]}])
  ok(!page.tdcUsable(bad), 'a clip that is not whole is not played');
console.log(`task display logic: ${checks} checks passed`);
