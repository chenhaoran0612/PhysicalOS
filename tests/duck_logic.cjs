// Pure-logic checks of web/duck.js (issue #63): what the skill model block says and draws.
//   node tests/duck_logic.cjs
const {readFileSync} = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');

const sandbox = {};
vm.createContext(sandbox);
const d = vm.runInContext(readFileSync('web/duck.js', 'utf8') +
  '\n;({duckKit, duckScore, duckOrigin, duckRobots, duckReason, duckRunLine, duckSpark, duckCurves, duckFigure, duckAgo, duckTrainingSource, duckShowRow, duckTrainingBlock, duckStage, duckHead, duckSkillLine, duckSeconds, duckRelease, duckEvidenceBlock, duckAcceptance, duckTraining, duckVersions, duckKits, duckChosen, duckKitQuery, duckTabs, duckState, duckReal, duckActions, duckSetBlock, duckWhen, duckUnit})', sandbox);

let checks = 0;
const ok = (condition, what) => { assert.ok(condition, what); checks += 1; };
const same = (actual, expected, what) => { assert.equal(JSON.stringify(actual), JSON.stringify(expected), what); checks += 1; };

const SHOWS = [
  {id: 'bow_roll', title: '鞠躬鞠过头', summary: '鞠躬后前滚。', status: 'delivered', status_name: '已交付', packaged: true,
    origin: {round: 40, update: 4, steps: 2048, device: 'Mac CPU'}, acceptance: {fixed: [10, 10], independent: [10, 10]}, note: ''},
  {id: 'drunk_circle', title: '醉鸭不倒', summary: '绕场两圈。', status: 'candidate', status_name: '候选', packaged: true,
    origin: {round: 19, update: 108, steps: 69120, device: 'Mac CPU'}, acceptance: {fixed: [10, 10], independent: [8, 10]}, note: '独立组 8/10。'},
  {id: 'recharge', title: '没电了', summary: '趴下再起来。', status: 'training', status_name: '训练中', packaged: false, note: '还没有打包的模型。'},
];

// ---- the kit as the page reads it
same(d.duckKit(undefined).shows, [], 'no state: no shows');
same(d.duckKit({shows: 'x', available: 1}).available, false, 'only true is available');
same(d.duckScore([8, 10]), '8/10', 'a score');
same(d.duckScore(null), '—', 'no score');
same(d.duckOrigin(SHOWS[1].origin), '第 19 轮第 108 次更新 · 69,120 步 · Mac CPU', 'where a model comes from');
same(d.duckRobots([{id: 'a', sim: {kind: 'mujoco', adapter: 'brainos.duck_body:body'}}, {id: 'b', sim: {kind: 'mujoco', adapter: 'brainos.mujoco_body:body'}}, {id: 'c'}, null]).map(r => r.id), ['a'], 'only simulated ducks');

// ---- what the stage says
const line = (status, asked) => d.duckRunLine(status, asked, SHOWS);
same(line(null), {text: '还没有连接到这个仿真小鸭', tone: ''}, 'nothing read yet');
same(line({running: true, state: 'idle', run_id: ''}), {text: '站在起点，可以开始', tone: ''}, 'standing');
same(line({running: false, state: 'idle', run_id: ''}).text, '这个仿真小鸭没有在运行', 'not running');
same(line({running: true, state: 'succeeded', run_id: 'old', show: 'bow_roll'}, {run_id: 'new', show: 'drunk_circle'}),
  {text: '正在准备「醉鸭不倒」…', tone: 'busy'}, 'asked, and the body still shows the run before');
same(line({running: true, state: 'running', run_id: 'r', show: 'bow_roll', phase: '贴地前滚一圈'}, {run_id: 'r', show: 'bow_roll'}),
  {text: '「鞠躬鞠过头」 · 贴地前滚一圈', tone: 'busy'}, 'performing names the phase');
same(line({running: true, state: 'succeeded', run_id: 'r', show: 'bow_roll', result: {success: true, duration_s: 4.54}}),
  {text: '「鞠躬鞠过头」完整演完，用时 4.54 秒', tone: 'good'}, 'done');
same(line({running: true, state: 'failed', run_id: 'r', show: 'bow_roll', result: {success: false, reason: 'timeout', duration_s: 8.7}}),
  {text: '「鞠躬鞠过头」没有成功：超时，没有按要求收尾，用时 8.70 秒', tone: 'bad'}, 'a failure says why, in words');
same(line({running: true, state: 'failed', run_id: 'r', show: 'bow_roll', result: {reason: 'some_new_reason'}}).text,
  '「鞠躬鞠过头」没有成功：some_new_reason', 'a reason without words is shown as it is');
same(line({running: true, state: 'stopped', run_id: 'r', show: 'bow_roll', result: {reason: 'stopped'}}), {text: '「鞠躬鞠过头」已停止', tone: ''}, 'stopped is not a failure');
same(line({running: true, state: 'error', run_id: 'r', show: 'bow_roll', error: '物理引擎进程退出了'}), {text: '物理引擎进程退出了', tone: 'bad'}, 'an engine problem');

// ---- rows of the list
const row = d.duckShowRow(SHOWS[0], true, false);
ok(row.includes('data-duck-run="bow_roll"') && !/data-duck-run="bow_roll" disabled/.test(row), 'a packaged model can be run');
ok(row.includes('<b>10/10</b> 固定组') && row.includes('<b>10/10</b> 独立组') && row.includes('已交付'), 'its two scores and status');
ok(/data-duck-run="bow_roll" disabled/.test(d.duckShowRow(SHOWS[0], true, true)), 'not while a show is performed');
ok(/data-duck-run="bow_roll" disabled/.test(d.duckShowRow(SHOWS[0], false, false)), 'not without a running duck');
ok(d.duckShowRow(SHOWS[0], false, false).includes('data-duck-replay="bow_roll"'), 'the replay needs no duck');
// ---- issue #67: a model is a skill of the robot
const SKILLED = {...SHOWS[0], skill: {id: 'duck.bow_roll', version: '40.4.0', title: '鞠躬鞠过头'}};
same(d.duckSkillLine(SHOWS[2]), '', 'a model without a package is no skill yet');
ok(d.duckSkillLine(SKILLED).includes('<code>duck.bow_roll</code><span>v40.4.0</span><span>添加仿真小鸭时自动装上</span>'), 'which skill it is, before a duck is there');
ok(d.duckSkillLine(SKILLED, {installed: true, error: ''}).includes('data-tone="good"') && d.duckSkillLine(SKILLED, {installed: true}).includes('已装在这个仿真小鸭上'), 'installed on the chosen duck');
const missing = d.duckSkillLine(SKILLED, {installed: false, error: '没有装上：<b>'});
ok(missing.includes('data-tone="bad"') && missing.includes('没有装到这个仿真小鸭上：没有装上：&lt;b&gt;'), 'not installed says why, escaped');
ok(d.duckShowRow(SKILLED, true, false, {installed: true}).includes('已装在这个仿真小鸭上'), 'the row carries the skill line');
const half = d.duckSkillLine(SKILLED, {installed: true, error: '已经装上，但没有登记到技能列表：x'});
ok(half.includes('data-tone="bad"') && half.includes('已经装上，但没有登记到技能列表：x') && !half.includes('没有装到'), 'installed but not registered says exactly that');
ok(!d.duckShowRow(SHOWS[0], true, false).includes('duck-skill'), 'a state from before has no skill line');
ok(d.duckHead({shows: SHOWS, engine: {mujoco: '3.10.0'}}).includes('都是这个品牌型号的技能'), 'the head says what the models are');
const training = d.duckShowRow(SHOWS[2], true, false);
ok(!training.includes('data-duck-run') && !training.includes('data-duck-replay') && training.includes('还没有打包的模型'), 'a show in training has no buttons');
ok(d.duckShowRow(SHOWS[1], true, false).includes('<b>8/10</b> 独立组') && d.duckShowRow(SHOWS[1], true, false).includes('duck-candidate'), 'a candidate says so');
ok(d.duckShowRow({...SHOWS[0], title: '<img onerror=1>'}, true, false).includes('&lt;img onerror=1&gt;'), 'text is escaped');
ok(d.duckShowRow({...SHOWS[0], packaged: false}, true, false).includes('这个安装里没有它的模型包'), 'a delivered model without its package here says so');

// ---- the stage with and without a duck
ok(d.duckStage({available: true, problem: ''}, []).includes('data-duck-add'), 'no duck: offer to add one');
const cannot = d.duckStage({available: false, problem: '这个安装包里没有它的机器人模型和技能模型'}, []);
ok(!cannot.includes('data-duck-add') && cannot.includes('没有它的机器人模型'), 'no kit: say why, no button');
ok(!d.duckStage({available: true}, [{id: 'a', name: '小鸭'}]).includes('duck-pick'), 'one duck: nothing to choose');
ok(d.duckStage({available: true}, [{id: 'a', name: '小鸭'}, {id: 'b', name: '小鸭 2'}]).includes('<option value="b"'), 'two ducks: a choice');
ok(d.duckHead({vendor: 'Microduck', model: 'AD-P102', engine: {mujoco: '3.10.0'}, shows: SHOWS}).includes('2 个模型包 · 在 MuJoCo 3.10.0 上验收和运行'), 'the head counts the packages');

// ---- training
same(d.duckSpark([[1, 4, 0, 10, 1], [1, 8, 5, 10, 2], [2, 4, 10, 10, 3]], 160, 36), '2.0,34.0 80.0,18.0 158.0,2.0', 'passes over the evaluations');
same(d.duckSpark([[1, 4, 7, 10, 1]], 160, 36), '2.0,11.6', 'one evaluation is one point');
same(d.duckSpark([[1, 4, null, 10], 'x', [1, 4, 3, 0]], 160, 36), '', 'nothing to draw');
same(d.duckFigure({round: 6, update: 4, successes: 10, episodes: 10, device: 'GPU'}), {score: '10/10', where: '第 6 轮第 4 次 · GPU'}, 'a figure');
same(d.duckFigure(null), {score: '—', where: ''}, 'no figure');
same([d.duckAgo(1000, 1030), d.duckAgo(1000, 1000 + 600), d.duckAgo(1000, 1000 + 7200), d.duckAgo(1000, 1000 + 3 * 86400), d.duckAgo(null, 5)],
  ['刚刚', '10 分钟前', '2 小时前', '3 天前', ''], 'how long ago');
ok(d.duckTrainingSource({source: 'live', last_update: 1000}, 1600).startsWith('来自本机的训练看板，训练文件最后变更于10 分钟前'), 'live');
ok(d.duckTrainingSource({source: 'snapshot', generated_at: 1000}, 1000 + 86400).includes('安装包里的记录') &&
  d.duckTrainingSource({source: 'snapshot'}, 5).includes('训练看板没有应答'), 'the copy in the kit says it is one');
same(d.duckTrainingSource({source: 'none', checking: true}, 5), '正在询问本机的训练看板…', 'asking');
ok(d.duckTrainingSource({source: 'none'}, 5).includes('没有训练记录'), 'nothing');
const block = d.duckTrainingBlock({source: 'live', dashboard: 'http://127.0.0.1:8767', rounds: 73, last_update: 10, tasks: [
  {id: 'water', title: '单脚探水', active: true, best: {round: 6, update: 4, successes: 10, episodes: 10, device: 'GPU'},
    latest: {round: 9, update: 8, successes: 7, episodes: 10, device: 'CPU'}, evaluations: 83, series: [[6, 4, 10, 10, 1], [9, 8, 7, 10, 2]]},
  {id: 'drunk', title: '旧版', active: false, best: null, latest: null, evaluations: 0, series: []}]}, 20);
ok(block.includes('href="http://127.0.0.1:8767/"') && block.includes('rel="noopener noreferrer"'), 'the full dashboard opens in its own window');
ok(block.includes('共 73 轮') && block.includes('>10/10<') && block.includes('>7/10<') && block.includes('83 次') && block.includes('<polyline'), 'best, latest, count and trend');
ok(block.includes('drunk · 历史版本') && block.includes('<td>—</td>'), 'an old version is marked and has no trend');
ok(!d.duckTrainingBlock({source: 'none', tasks: []}, 5).includes('<table'), 'no table without tasks');
const hostile = d.duckTrainingBlock({source: 'live', tasks: [{id: 't', title: 't', active: true, evaluations: '<b>9</b>',
  best: {round: 1, update: 1, successes: 1, episodes: '<img src=x>'}, latest: null, series: []}]}, 5);
ok(!hostile.includes('<img') && !hostile.includes('<b>9'), 'figures from the dashboard are never markup');

// ---- issue #79: each model's time, its training and acceptance, the versions before it
same([d.duckSeconds([16.76, 16.78]), d.duckSeconds([17.9, 17.9]), d.duckSeconds(null), d.duckSeconds([1, 'x'])], ['16.76–16.78 秒', '17.90 秒', '', ''], 'a time on the show clock');
same(d.duckRelease({round: 132, update: 1, fixed: [10, 10], independent: [10, 10], seconds: [16.76, 16.78], device: 'Mac CPU'}),
  {score: '10/10 · 10/10', where: '第 132 轮第 1 次 · 16.76–16.78 秒 · Mac CPU'}, 'the delivered version');
same(d.duckRelease(null), {score: '—', where: ''}, 'no delivered version');
const water = {id: 'water', title: '单脚探水', summary: '探水。', status: 'delivered', status_name: '已交付', packaged: true, seconds: [16.76, 16.78],
  origin: {round: 132, update: 1, steps: 3456, device: 'Mac CPU'}, acceptance: {fixed: [10, 10], independent: [10, 10]}, history: [{round: 6}]};
const waterRow = d.duckShowRow(water, true, false, null, true);
ok(waterRow.includes('每段 16.76–16.78 秒') && waterRow.includes('data-duck-evidence="water"') && waterRow.includes('aria-expanded="true"'), 'a model row has its time and its records');
const archived = d.duckShowRow({id: 'drunk', title: '旧版', summary: '短。', status: 'archived', status_name: '已归档', packaged: false, note: '不再交付。', history: [{round: 3}]}, true, false, null, false);
ok(archived.includes('duck-archived') && archived.includes('data-duck-evidence="drunk"') && !archived.includes('data-duck-run') && !archived.includes('没有它的模型包'),
  'an archived model has no run button but its records');
const evidence = {show: 'water', title: '单脚探水', problem: '', versions: [
  {current: true, in_kit: true, round: 132, update: 1, steps: 3456, device: 'Mac CPU', acceptance: {fixed: [10, 10], independent: [10, 10]}, independent_from: 3293174000, seconds: [16.76, 16.78]},
  {current: false, in_kit: false, round: 6, update: 4, steps: 8192, device: 'NVIDIA A100', acceptance: {fixed: [10, 10], independent: [10, 10]}, independent_from: 1826014600}],
  records: {checkpoint_sha256: 'c', protocol: {min_s: 15, max_s: 30},
    training: {updates: 1, requested_updates: 12, steps: 3456, stop_reason: '固定组十个起姿全部通过后停止', device: 'Mac CPU', torch: '2.5.1', mujoco: '3.10.0',
      method: 'residual PPO', config: {num_envs: 4, learning_rate: 2e-6}},
    groups: [{id: 'fixed', name: '固定组', passed: 10, total: 10, min_s: 16.78, max_s: 16.78, cases: [{seed: 1700003000, success: true, steps: 839, duration_s: 16.78, recording: true}]},
      {id: 'independent', name: '独立组', passed: 9, total: 10, min_s: 16.76, max_s: 16.78, cases: [{seed: 3293174000, success: false, reason: 'nonfoot_ground_contact', steps: 300, duration_s: 6, recording: false}]},
      {id: 'zero', name: '独立组 · 只按编舞', passed: 7, total: 10, min_s: null, max_s: null, cases: []}]}};
const task = {id: 'water', run_count: 7, run_steps: 1154432, evaluations: 84, runs: [{round: 6, state: 'completed', updates: 4, steps: 8192, device: 'cuda'}, {round: 132, state: 'startup_failed', updates: null, steps: 0, device: 'CPU'}]};
const panel = d.duckEvidenceBlock(evidence, {tasks: [task]});
ok(panel.includes('第 132 轮第 1 次更新') && panel.includes('3,456') && panel.includes('1 / 最多 12') && panel.includes('学习率') && panel.includes('residual PPO'), 'the training run and its settings');
ok(panel.includes('一共训练了 <b>7</b> 轮') && panel.includes('1,154,432') && panel.indexOf('第 132 轮</td>') < panel.indexOf('第 6 轮</td>') && panel.includes('没有启动'), 'the runs, newest first');
ok(panel.includes('data-duck-recording="water|fixed|1700003000"') && !panel.includes('water|independent|3293174000'), 'a recording plays only where there is one');
ok(panel.includes('没有通过：脚以外的部位触地') && panel.includes('15–30 秒'), 'a failed episode says why; the rule is said');
ok(panel.includes('<b>7/10</b> 对照') && panel.includes('从 7 个提高到 9 个'), 'the control without the trained correction');
ok(panel.includes('随这个安装带来') && panel.includes('旧版本，不随这个安装带来') && panel.includes('起姿 1826014600 起'), 'every version, the old ones marked');
ok(d.duckEvidenceBlock({show: 'water', loading: true}, null).includes('正在读取') && d.duckEvidenceBlock(null, null) === '', 'loading and closed');
ok(d.duckEvidenceBlock({...evidence, records: null, problem: ''}, null).includes('没有逐场的验收记录') &&
  d.duckEvidenceBlock(evidence, null).includes('本机的训练看板没有应答'), 'what is missing is said');
const nasty = d.duckEvidenceBlock({...evidence, records: {...evidence.records, training: {...evidence.records.training, method: '<img src=x onerror=1>'},
  groups: [{id: 'fixed', name: '<b>x</b>', passed: 1, total: 1, cases: [{seed: '<i>1</i>', success: true, steps: 1, duration_s: 1, recording: true}]}]}}, null);
ok(!nasty.includes('<img') && !nasty.includes('<b>x') && !nasty.includes('<i>1'), 'what the records say is never markup');
const trained = d.duckTrainingBlock({source: 'live', tasks: [{id: 'water', title: '单脚探水', active: true, best: null, latest: null, evaluations: 84, series: [],
  release: {round: 132, update: 1, fixed: [10, 10], independent: [10, 10], seconds: [16.76, 16.78]}, run_count: 7, run_steps: 1154432}]}, 5);
ok(trained.includes('交付的版本') && trained.includes('10/10 · 10/10') && trained.includes('7 轮') && trained.includes('1,154,432 步'), 'the table has the delivered version and the training');

// ---- issue #101: a second duck with skill models
const MICRO = {profile_id: 'microduck-adp102', vendor: 'Microduck', model: 'AD-P102', adapter: 'brainos.duck_body:body', shows: SHOWS, engine: {}};
const WONDER = {profile_id: 'hiwonder-wonderduck', vendor: '幻尔科技', model: 'WonderDuck', adapter: 'brainos.duck_body:wonderduck',
  shows: [{id: 'penalty', title: '假动作点球', packaged: true}, {id: 'bow_roll', title: '鞠躬鞠过头', packaged: false}], engine: {}};
same(d.duckKits().length, 0, 'no state: no ducks');
sandbox.state = {duck_kit: MICRO};
same(d.duckKits().map(k => k.profile_id), ['microduck-adp102'], 'a state from before the second duck still shows the one');
sandbox.state = {duck_kit: MICRO, duck_kits: [MICRO, WONDER, {profile_id: 'empty', shows: []}]};
same(d.duckKits().map(k => k.profile_id), ['microduck-adp102', 'hiwonder-wonderduck'], 'a duck without shows has no tab');
same(d.duckKit().profile_id, 'microduck-adp102', 'the first duck is shown until another is chosen');
same(d.duckChosen(d.duckKits(), 'nobody').profile_id, 'microduck-adp102', 'an unknown choice falls back to the first');
same(d.duckKitQuery(), '', 'the first duck is asked for as it always was');
same(d.duckTabs([MICRO], 'microduck-adp102'), '', 'one duck: no tabs');
const tabs = d.duckTabs(d.duckKits(), 'hiwonder-wonderduck');
ok(tabs.includes('data-duck-kit="hiwonder-wonderduck"') && /aria-selected="true" data-duck-kit="hiwonder-wonderduck"/.test(tabs) && tabs.includes('幻尔科技 · WonderDuck<span>1</span>'),
  'a tab per duck, the chosen one marked, with how many packages it has');
d.duckState.kit = 'hiwonder-wonderduck';
same(d.duckKit().model, 'WonderDuck', 'the chosen duck is the one that is read');
same(d.duckKitQuery(), '&kit=hiwonder-wonderduck', 'the other duck is named when its video is asked for');
ok(d.duckHead(d.duckKit()).includes('/robot_images/hiwonder-wonderduck.webp'), 'the head shows the chosen duck\'s picture');
const two = [{id: 'a', sim: {adapter: 'brainos.duck_body:body'}}, {id: 'b', sim: {adapter: 'brainos.duck_body:wonderduck'}}];
same(d.duckRobots(two, d.duckKit().adapter).map(r => r.id), ['b'], 'only the simulated robots of the chosen duck');
same(d.duckRobots(two).map(r => r.id), ['a'], 'and the Microduck\'s without an adapter named');
d.duckState.kit = '';
same(d.duckOrigin({round: 17, update: 8750, device: 'NVIDIA A100'}), '第 17 轮第 8750 次更新 · NVIDIA A100', 'no step count: none is shown');
same(d.duckTrainingSource({source: 'snapshot', dashboard: '', trained_on: '训练在 A100 服务器上进行'}, 5), '安装包里的记录，训练在 A100 服务器上进行', 'a duck trained elsewhere: no dashboard is spoken of');
const swept = d.duckAcceptance({show: 'penalty', records: {protocol: {}, facts: [['力矩峰值', '<b>0.79</b> N·m']], real_robot: ['真机：18.6 秒，没摔'],
  groups: [{id: 'fixed', name: '固定组', passed: 10, total: 10, cases: []}, {id: 'independent', name: '独立组', passed: 10, total: 10, cases: []},
    {id: 'sweep-a', name: '延迟 3 步 · 6.4 V', passed: 10, total: 10, extra: true, min_s: 17.9, max_s: 17.9, cases: [{seed: 1, success: true}]},
    {id: 'sweep-b', name: '延迟 6 步 · 8.4 V', passed: 9, total: 10, extra: true, cases: []}]}});
ok(swept.includes('条件扫描 <b>19/20</b>') && swept.includes('延迟 6 步 · 8.4 V') && swept.includes('<span class="duck-fail">9/10'), 'the sweep is one table with a line per condition, a failed one marked');
ok((swept.match(/duck-cases/g) || []).length === 3, 'the sweep\'s episodes are not listed one by one');
ok(swept.includes('真机上跑过') && swept.includes('真机：18.6 秒，没摔') && swept.includes('&lt;b&gt;0.79') && !swept.includes('<b>0.79'), 'facts and real-robot lines are shown as text');
ok(!d.duckAcceptance({show: 'x', records: {protocol: {}, groups: [{id: 'fixed', name: '固定组', passed: 1, total: 1, cases: []}]}}).includes('条件扫描'), 'no sweep, no table');

// issue #101, second round: the curves of every training run
const CURVES = {source: '训练服务器<b>', delivered: {run: 2, iteration: 4}, runs: [
  {number: 1, label: 'v1', first: 0, last: 3, logged: 300, points: [[0, 1.5, 20], [1, 2.5, 40], [3, 6, 80]]},
  {number: 2, label: 'v2<i>', first: 2, last: 5, logged: 400, points: [[2, 5, 70], [5, 9, 120]]}]};
const drawn = d.duckCurves(CURVES);
same(d.duckCurves(null) + d.duckCurves({runs: []}), '', 'no curves, nothing drawn');
ok((drawn.match(/<svg class="duck-curve"/g) || []).length === 2 && drawn.includes('平均回报') && drawn.includes('平均回合长度（步）'), 'reward and episode length, one chart each');
ok((drawn.match(/duck-curve-run"/g) || []).length === 2 && (drawn.match(/duck-curve-chosen"/g) || []).length === 2 && (drawn.match(/duck-curve-dot/g) || []).length === 2,
  'every run is a line; the delivered run is drawn apart and marked');
ok(drawn.includes('有日志的训练 <b>2</b> 次') && drawn.includes('的第 <b>4</b> 次迭代') && !drawn.includes('之前的日志没有留下'), 'the sentence says how many runs and where the delivered model came from');
ok(drawn.includes('v2&lt;i&gt;') && !drawn.includes('v2<i>') && drawn.includes('训练服务器&lt;b&gt;'), 'run names and the source are shown as text');
ok(drawn.includes('points="46.0,108.3 147.2,95.2 349.6,49.3"') && drawn.includes('points="248.4,62.4 552.0,10.0"'), 'the runs share one iteration axis and a value axis from zero');
ok(drawn.includes('<tr data-chosen="true"><td>v2&lt;i&gt; · 交付的版本</td><td>2 – 5</td><td>9.0</td><td>120</td>'), 'the table has every run, the latest first, with its last values');
const training_only = d.duckCurves({runs: [{number: 1, label: '12-02 00:22', first: 4501, last: 4600, logged: 9, points: [[4501, 3, 5], [4600, 4, 6]]}], delivered: null});
ok(training_only.includes('还没有交付的版本') && training_only.includes('第 4501 次迭代之前的日志没有留下') && !training_only.includes('duck-curve-dot'), 'a show still in training has no mark; missing early logs are said');
ok(d.duckShowRow({...SHOWS[2], curves: true}, true, false).includes('data-duck-evidence'), 'a show without a package but with curves opens its records');

// issue #101, third round: the real robot's runs, the ready-made actions, the show
same(d.duckReal(null) + d.duckReal({runs: []}), '', 'no real runs, nothing drawn');
same(d.duckUnit(7.96, ' V') + d.duckUnit(undefined, ' V'), '8 V—', 'a figure is rounded to one place; none is a dash');
ok(d.duckWhen('nonsense') === '' && /^\d+ 月 \d+ 日 \d\d:\d\d$/.test(d.duckWhen('2026-12-02T16:05:00+08:00')), 'a time is month, day, hour and minute');
const realDrawn = d.duckReal({total: 3, passed: 1, serial: 'WD<1>', source: '真机日志<b>', runs: [
  {started_at: '2026-12-02T16:05:00+08:00', kind: 'show', variant: 'full<i>', status: 'succeeded', seconds: 18.62, max_tilt_deg: 21.04, battery_v: 7.9, hottest_servo_c: 41},
  {started_at: '2026-12-02T17:00:00+08:00', kind: 'skill', status: 'failed', fell_at_s: 9.33, seconds: 9.33},
  {started_at: '2026-12-02T18:00:00+08:00', kind: 'odd<b>', status: 'failed'}]});
ok(realDrawn.includes('跑过 <b>3</b> 次，<b>1</b> 次做完没摔') && realDrawn.includes('WD&lt;1&gt;') && realDrawn.includes('真机日志&lt;b&gt;'), 'how often it ran and how often it went through; serial and source as text');
ok(realDrawn.includes('整场演出（full&lt;i&gt;）') && realDrawn.includes('<td>18.6 秒</td><td>21°</td><td>7.9 V</td><td>41 °C</td>'), 'a run names its occasion and its figures');
ok(realDrawn.includes('第 9.33 秒摔倒') && realDrawn.includes('没有做完') && realDrawn.includes('odd&lt;b&gt;') && realDrawn.includes('不等于通过验收'), 'a fall says when; an unknown occasion is shown as text; no referee is said');
const KIT = {actions: [{id: 'get_up', title: '起身<b>', summary: '从坐姿站起来。', packaged: true, skill: 'wonderduck.get_up'},
  {id: 'rest', title: '坐下休息', summary: '坐下卸电。', packaged: false, skill: 'wonderduck.rest'}]};
same(d.duckActions({}, true, false, {}, '') + d.duckActions({actions: []}, true, false, {}, ''), '', 'a duck without ready-made actions has no such list');
const listed = d.duckActions(KIT, true, false, {}, 'rest');
ok((listed.match(/duck-factory/g) || []).length === 2 && listed.includes('起身&lt;b&gt;') && listed.includes('不是我们训练的'), 'each action is marked as ready-made, its name shown as text');
ok(listed.includes('data-duck-run="get_up" >') && !listed.includes('data-duck-run="rest"') && listed.includes('这个安装里没有它的动作包'), 'only a packaged action can be run');
ok(listed.includes('data-duck-evidence="rest" aria-expanded="true"') && listed.includes('data-duck-evidence="get_up" aria-expanded="false"'), 'the open one is marked');
ok(d.duckActions(KIT, true, true, {}, '').includes('data-duck-run="get_up" disabled') && d.duckActions(KIT, false, false, {}, '').includes('data-duck-run="get_up" disabled'), 'no run while another is on, or without a robot');
const SET = {model: 'WonderDuck', script: {title: '小黄鸭演出', about: '按顺序做完每一幕<b>', acts: [{number: 1, title: '问好', skills: ['get_up', 'gone']}],
  skills: {get_up: {title: '起身'}}}, real: {runs: 35, serial: 'WD1'}, imported: 0, notes: ['还没有真机<i>']};
same(d.duckSetBlock(null) + d.duckSetBlock({model: 'x'}), '', 'no show script, no block');
const empty = d.duckSetBlock(SET, false);
ok(empty.includes('WonderDuck 小黄鸭演出') && empty.includes('<b>1</b><span>问好</span><small>起身 → gone</small>') && empty.includes('做完每一幕&lt;b&gt;'), 'the acts in order, each with its skills by name');
ok((empty.match(/data-have="false"/g) || []).length === 4 && empty.includes('data-duck-setup >建立演出任务'), 'nothing made yet: the button makes it');
ok(empty.includes('真机运行记录 <b>35</b> 次（序列号 WD1），已导入 <b>0</b> 次') && empty.includes('接入真机后再建立一次') && empty.includes('还没有真机&lt;i&gt;'), 'real runs wait for the real robot; notes as text');
ok(d.duckSetBlock(SET, true).includes('data-duck-setup disabled>正在建立…'), 'being made: the button waits');
const whole = d.duckSetBlock({...SET, sim_robot_id: 'r', task_id: 't', application_id: 'a', real_robot_id: 'w', imported: 35, notes: []}, false);
ok((whole.match(/data-have="true"/g) || []).length === 4 && whole.includes('再检查一次') && !whole.includes('接入真机后'), 'everything there: the button only checks');
ok(d.duckSetBlock({...SET, sim_robot_id: 'r', task_id: 't', application_id: 'a', real_robot_id: 'w', imported: 3}, false).includes('建立演出任务'), 'real runs not all in: still to be made');
ok(d.duckEvidenceBlock({show: 'get_up', action: true, real: null}, null).includes('出厂动作') && d.duckEvidenceBlock({show: 'get_up', action: true}, null).includes('还没有真机记录'), 'an action opens with its real runs only');

console.log(`duck_logic: ${checks} checks passed`);
