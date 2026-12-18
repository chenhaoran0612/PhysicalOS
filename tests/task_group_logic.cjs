// Pure-logic checks of web/task_group.js (issue #108): the line-up and its rows, an action for all robots,
// which run the time line shows, and what the section says in each state.
//   node tests/task_group_logic.cjs
const {readFileSync} = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');

// Helpers of web/app.js, written as they are there.
const escapes = {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'};
const h = v => String(v ?? '').replace(/[&<>"']/g, c => escapes[c]);
const button = (text, action, cls = '', id = '', disabled = false) =>
  `<button type="button" class="button ${cls}" data-action="${action}" ${id ? `data-id="${h(id)}"` : ''} ${disabled ? 'disabled' : ''}>${text}</button>`;
const sandbox = {h, button, icon: name => `<i data-icon="${name}"></i>`};
vm.createContext(sandbox);
const page = vm.runInContext(readFileSync('web/task_group.js', 'utf8') +
  '\n;({tgLabel, tgClock, tgWithRobots, tgMoved, tgOffered, tgTargets, tgDefaults, tgShownRun, tgSpan, tgRealUsed, tgSection, tgLaneEnd, tgEnd, TG_ALL})', sandbox);

let checks = 0;
const check = (name, fn) => { fn(); checks += 1; };
const plain = value => JSON.parse(JSON.stringify(value));

const robot = (id, more = {}) => ({id, name: '机器人 ' + id, product_label: '甲 一型', simulated: true, connected: true, ...more});
const cue = (id, lane, at_s, more = {}) => ({id, lane, at_s, duration_s: 4, skill_id: 'wave', title: '挥手', parameters: {}, ...more});
const view = (more = {}) => ({project_id: 't1', robots: [robot('a'), robot('b', {product_label: '乙 二型'}), robot('c', {simulated: false})],
  cues: [cue('c1', 0, 0), cue('c2', 1, 0), cue('c3', 0, 6)], updated_at: '2026-12-10T10:00:00+0800', duration_s: 10,
  account_robots: [robot('a'), robot('b'), robot('c'), robot('d')], run: null, busy_elsewhere: false,
  limits: {robots: 20, cues: 500, default_duration_s: 10}, ...more});
const skills = {a: {available: true, items: [{id: 'wave', title: '挥手', parameters: [{name: 'times', default: 2}, {name: 'seed'}]}, {id: 'bow', title: '鞠躬', compatible: false}]},
  b: {available: true, items: [{id: 'wave', title: '挥手'}, {id: 'spin', title: '转圈'}]}, c: {available: false, items: [], error: '没有连接'}};

check('numbers and clock', () => {
  assert.deepEqual([page.tgLabel(0), page.tgLabel(11), page.tgClock(0), page.tgClock(75.4), page.tgClock(600)], ['01', '12', '0:00', '1:15', '10:00']);
});

check('the picker keeps the order, appends new robots, and drops the cues of a robot that left', () => {
  const plan = {robots: ['a', 'b', 'c'], cues: [cue('c1', 0, 0), cue('c2', 1, 0), cue('c3', 2, 0)]};
  const next = plain(page.tgWithRobots(plan, ['d', 'c', 'a']));
  assert.deepEqual(next.robots, ['a', 'c', 'd']);
  assert.deepEqual(next.cues.map(c => [c.id, c.lane]), [['c1', 0], ['c3', 1]]);
  assert.deepEqual(plain(page.tgWithRobots(plan, [])), {robots: [], cues: []});
});

check('a row moves with its cues; the ends do not move further', () => {
  const plan = {robots: ['a', 'b', 'c'], cues: [cue('c1', 0, 0), cue('c2', 1, 0), cue('c3', 2, 0)]};
  const up = plain(page.tgMoved(plan, 2, -1));
  assert.deepEqual(up.robots, ['a', 'c', 'b']);
  assert.deepEqual(up.cues.map(c => [c.id, c.lane]), [['c1', 0], ['c2', 2], ['c3', 1]]);
  assert.equal(page.tgMoved(plan, 0, -1), plan);
  assert.equal(page.tgMoved(plan, 2, 1), plan);
});

check('each robot is offered its own skills; all robots the union, without what does not fit', () => {
  const v = view();
  assert.deepEqual(plain(page.tgOffered(v, skills, 0)).map(s => s.id), ['wave']);
  assert.deepEqual(plain(page.tgOffered(v, skills, 1)).map(s => s.id), ['wave', 'spin']);
  assert.deepEqual(plain(page.tgOffered(v, skills, 2)), []);
  assert.deepEqual(plain(page.tgOffered(v, skills, page.TG_ALL)).map(s => s.id), ['wave', 'spin']);
  assert.deepEqual(plain(page.tgOffered(v, undefined, page.TG_ALL)), []);
});

check('an action for all goes to the robots that have the skill and names the others', () => {
  const v = view();
  assert.deepEqual(plain(page.tgTargets(v, skills, page.TG_ALL, 'wave')), {lanes: [0, 1], without: ['03']});
  assert.deepEqual(plain(page.tgTargets(v, skills, page.TG_ALL, 'spin')), {lanes: [1], without: ['01', '03']});
  assert.deepEqual(plain(page.tgTargets(v, skills, 0, 'spin')), {lanes: [], without: ['01']});
});

check('a new cue takes the declared defaults', () => {
  assert.deepEqual(plain(page.tgDefaults(skills.a.items[0])), {times: 2});
  assert.deepEqual(plain(page.tgDefaults(undefined)), {});
});

check('where a row and the plan end', () => {
  const cues = view().cues;
  assert.deepEqual([page.tgLaneEnd(cues, 0), page.tgLaneEnd(cues, 1), page.tgLaneEnd(cues, 2), page.tgEnd(cues)], [10, 4, 0, 10]);
});

check('the time line shows the run under way, or the last one while the plan is unchanged', () => {
  const run = {state: 'finished', started_at: '2026-12-10T10:05:00+0800', summary: {last_ended_s: 31}};
  assert.equal(page.tgShownRun(view()), null);
  assert.equal(page.tgShownRun(view({run})), run);
  assert.equal(page.tgShownRun(view({run, updated_at: '2026-12-10T10:06:00+0800'})), null);
  const running = {state: 'running', started_at: '2026-12-10T09:00:00+0800'};
  assert.equal(page.tgShownRun(view({run: running})), running);
  assert.deepEqual(plain(page.tgSpan(view())), {total: 20, marks: [0, 5, 10, 15, 20], step: 5});
  assert.equal(page.tgSpan(view({run})).total, 35);                         // a run that took longer than planned is shown whole
  assert.equal(page.tgSpan(view({cues: [cue('x', 0, 0, {duration_s: 350})]})).step, 30);
});

check('a real robot counts only when it has a cue', () => {
  assert.equal(page.tgRealUsed(view()), false);
  assert.equal(page.tgRealUsed(view({cues: [cue('c9', 2, 0)]})), true);
});

check('the section: loading, failed, no line-up, a plan, a run, the last run', () => {
  const task = {id: 't1', name: '群舞 <1>'};
  assert.match(page.tgSection(task, undefined), /aria-busy="true"/);
  assert.match(page.tgSection(task, {error: '读不到 <x>'}), /读不到 &lt;x&gt;.*tgroup-reload/);
  const none = page.tgSection(task, {view: view({robots: [], cues: []})});
  assert.match(none, /可以是不同品牌型号的机器人/);
  assert.match(none, /data-action="tgroup-robots"/);
  assert.match(page.tgSection(task, {view: view({robots: [], cues: [], account_robots: []})}), /data-action="go-robots"/);

  const planned = page.tgSection(task, {view: view()});
  assert.equal((planned.match(/class="tg-lane"/g) || []).length, 3);
  assert.equal((planned.match(/class="tg-cue"/g) || []).length, 3);
  assert.match(planned, /甲 一型 · 仿真 · 已连接/);
  assert.match(planned, /乙 二型/);
  assert.match(planned, /真机/);
  assert.match(planned, /style="left:30\.000%;width:20\.000%"/);          // 6 s and 4 s of 20
  assert.match(planned, /data-action="tgroup-start" {2}>/);
  assert.doesNotMatch(planned, /tgroup-stop/);
  assert.match(page.tgSection(task, {view: view({cues: []})}), /data-action="tgroup-start" {2}disabled/);
  assert.match(page.tgSection(task, {view: view({busy_elsewhere: true})}), /另一个任务的多机运行正在进行/);
  assert.match(page.tgSection(task, {view: view({robots: [{id: 'x', label: '01', gone: true, name: ''}], cues: []})}), /这台机器人已经删除/);

  const run = {id: 'r', state: 'running', clock_s: 3, duration_s: 10, started_at: '2026-12-10T10:05:00+0800',
    summary: {succeeded: 1, failed: 0, skipped: 0, pending: 1, sent: 0, running: 1, last_ended_s: 4},
    robots: [{label: '01', state: 'ready', reason: ''}, {label: '02', state: 'out', reason: '摔倒了 <b>', stop_error: '没有确认'}, {label: '03', state: 'idle', reason: ''}],
    cues: [{id: 'c1', status: 'succeeded'}, {id: 'c2', status: 'failed', error: '摔倒了'}, {id: 'c3', status: 'pending'}]};
  const live = page.tgSection(task, {view: view({run})});
  assert.match(live, /正在运行<\/b> <span data-tg-clock>0:03 \/ 0:10<\/span> · 已做完 1 \/ 3 个动作/);
  assert.match(live, /tg-cue is-succeeded/);
  assert.match(live, /tg-cue is-failed/);
  assert.match(live, /02 号<\/b> 已退出：摔倒了 &lt;b&gt;（停止没有确认：没有确认，请到现场看这台机器人）/);
  assert.match(live, /data-action="tgroup-stop"/);
  assert.doesNotMatch(live, /tgroup-add|tgroup-up|tgroup-start/);
  assert.match(live, /data-tg-now/);
  assert.match(page.tgSection(task, {view: view({run: {...run, clock_s: -2.2}})}), /3 秒后开始/);

  const ended = {...run, state: 'stopped', stop_reason: '运行被停止', summary: {...run.summary, skipped: 2, pending: 0, running: 0}};
  const last = page.tgSection(task, {view: view({run: ended})});
  assert.match(last, /上次运行：已停止<\/b> 完成 1 · 失败 0 · 没有做 2 · 运行被停止/);
  assert.match(last, /tg-run is-warn/);
  assert.match(page.tgSection(task, {view: view({run: ended, updated_at: '2026-12-10T11:00:00+0800'})}), /之后改过编排/);
  const good = {...run, state: 'finished', summary: {succeeded: 3, failed: 0, skipped: 0}, robots: []};
  assert.match(page.tgSection(task, {view: view({run: good})}), /tg-run is-good/);
});

console.log(`task_group_logic: ${checks} checks passed`);
