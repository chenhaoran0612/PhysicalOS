// Pure-logic checks of web/compute_stats.js (issue #88): the four figures of 平台模型与算力 come from what
// was recorded, a figure with nothing behind it says so, the rows are narrowed by the chips, and what a
// person or a device typed is never markup.
//   node tests/compute_stats_logic.cjs        (from the repository root)
const {readFileSync} = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');

// Helpers of web/app.js, written as they are there.
const escapes = {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'};
const h = v => String(v ?? '').replace(/[&<>"']/g, c => escapes[c]);
const button = (text, action, cls = '', id = '', disabled = false) =>
  `<button type="button" class="button ${cls}" data-action="${action}" ${id ? `data-id="${h(id)}"` : ''} ${disabled ? 'disabled' : ''}>${text}</button>`;
const badge = (text, cls = '') => `<span class="status ${cls}"><i class="dot"></i>${h(text)}</span>`;
const empty = (title, sub, b = '') => `<div class="empty"><b>${title}</b>${sub}${b ? `<div>${b}</div>` : ''}</div>`;
const notice = (text, warn = false) => `<div class="notice ${warn ? 'warn' : ''}"><span>↗</span><div>${text}</div></div>`;
const sandbox = {h, button, badge, empty, notice, date: v => 'D:' + v};
vm.createContext(sandbox);
const cs = vm.runInContext(readFileSync('web/compute_stats.js', 'utf8') +
  '\n;({csWhole, csTokens, csTokenText, csDuration, csCards, csFilterRows, csRowView, csTable, csBody, CS_FILTERS})', sandbox);

let checks = 0;
const ok = (condition, what) => { assert.ok(condition, what); checks += 1; };
const same = (actual, expected, what) => { assert.deepEqual(JSON.parse(JSON.stringify(actual ?? null)), expected, what); checks += 1; };
const count = (text, part) => text.split(part).length - 1;

const NOTHING = {
  inference: {tokens: 0, input: 0, cached: 0, output: 0, reasoning: 0, sessions: 0, models: []},
  agent: {sessions: 0, active: 0, completed: 0, failed: 0, interrupted: 0, modes: []},
  simulation: {robots: 0, running: 0, runs: 0, succeeded: 0, seconds: 0, evaluations: 0, cases: 0, environments: 0},
  training: {rounds: 0, open: 0, accepted: 0, versions: 0, steps: 0, models: 0},
  records: [], records_total: 0,
};
const ROWS = [
  {type: 'version', id: 'hubv-1', categories: ['training'], at: '2026-11-28T13:20:00+00:00', model_name: '假动作点球', label: '第 6 轮 · 第 108 次更新', steps: 2048, device: 'GPU'},
  {type: 'run', id: 'run-a', categories: ['simulation'], at: '2026-11-28T12:50:25+00:00', kind: 'onsite', target: 'eval-1', robot: '仿真小鸭', duration_s: 18.3, status: 'succeeded', operation_id: 'op-a'},
  {type: 'session', id: 's-b', categories: ['agent'], at: '2026-11-28T12:41:15+00:00', name: '生成仿真环境', mode: 'engineering', mode_name: '工程任务', model: 'gpt-x', tokens: 0, status: 'failed', task: '办公室巡检'},
  {type: 'evaluation', id: 'hube-1', categories: ['simulation'], at: '2026-11-28T03:00:00+00:00', model_name: '点头', status: 'done', passed: 9, total: 10, cases: 10, duration_s: 41},
  {type: 'round', id: 'hubr-1', categories: ['training'], at: '2026-11-28T02:46:00+00:00', model_name: '假动作点球', number: 1, status: 'accepted'},
  {type: 'session', id: 's-a', categories: ['agent', 'inference'], at: '2026-11-28T02:40:16+00:00', name: '样机 · 本体调查', mode: 'discovery', mode_name: '本体调查', model: 'gpt-x', tokens: 31192, status: 'interrupted', task: ''},
];
const USED = {
  inference: {tokens: 31192, input: 30940, cached: 3200, output: 252, reasoning: 0, sessions: 1, models: [{model: 'gpt-x', sessions: 1, tokens: 31192}]},
  agent: {sessions: 3, active: 1, completed: 0, failed: 1, interrupted: 1, modes: [{mode: 'engineering', name: '工程任务', sessions: 2}, {mode: 'discovery', name: '本体调查', sessions: 1}]},
  simulation: {robots: 2, running: 1, runs: 5, succeeded: 4, seconds: 125.4, evaluations: 1, cases: 10, environments: 1},
  training: {rounds: 1, open: 0, accepted: 1, versions: 1, steps: 2048, models: 1},
  records: ROWS, records_total: ROWS.length,
};

// ---- numbers
same(cs.csTokens(0), ['0', 'Tokens'], 'no Tokens is 0');
same(cs.csTokens(9999), ['9,999', 'Tokens'], 'a small count stays whole');
same(cs.csTokens(31192), ['3.1', '万 Tokens'], 'tens of thousands in 万');
same(cs.csTokens(2500000), ['250', '万 Tokens'], 'millions in whole 万');
same(cs.csTokens(123400000), ['1.23', '亿 Tokens'], 'hundreds of millions in 亿');
same(cs.csTokens('many'), ['0', 'Tokens'], 'what is not a number is 0');
same([cs.csDuration(0), cs.csDuration(null), cs.csDuration(18.3), cs.csDuration(125.4), cs.csDuration(3780)], ['', '', '18 秒', '2 分 5 秒', '1 小时 3 分'], 'durations');
same(cs.csDuration(4.5), '4.5 秒', 'a short run keeps its tenth');

// ---- the four figures
const none = cs.csCards(NOTHING, '');
same(none.map(c => [c.key, c.value]), [['training', '0'], ['inference', '0'], ['simulation', '0'], ['agent', '0']], 'nothing recorded: four zeros, in the page\'s order');
ok(none.every(c => /还没有/.test(c.note)), 'a zero says that nothing was recorded yet: ' + none.map(c => c.note).join(' | '));
const used = Object.fromEntries(cs.csCards(USED, '¥ 12.50').map(c => [c.key, c]));
same([used.inference.value, used.inference.unit], ['3.1', '万 Tokens'], 'the Tokens of the sessions');
ok(/1 次会话调用了模型/.test(used.inference.note) && /输入 3\.1 万 Tokens，输出 252 Tokens/.test(used.inference.note), used.inference.note);
ok(/最多：gpt-x/.test(used.inference.note) && /TokenFans 余额 ¥ 12\.50/.test(used.inference.note), used.inference.note);
ok(!/余额/.test(cs.csCards(USED, '').find(c => c.key === 'inference').note), 'no balance is shown when none is known');
ok(/TokenFans 余额 ¥ 3\.00/.test(cs.csCards(NOTHING, '¥ 3.00')[1].note), 'the balance is shown before any usage too');
same([used.simulation.value, used.simulation.unit], ['6', '次仿真'], 'skill runs and model evaluations in the simulation');
ok(/技能运行 5 次，模型评测 1 次/.test(used.simulation.note) && /累计 2 分 5 秒/.test(used.simulation.note) && /仿真机器人 2 台（1 台运行中）/.test(used.simulation.note) && /仿真环境 1 个/.test(used.simulation.note), used.simulation.note);
same([used.agent.value, used.agent.unit], ['3', '次会话'], 'the sessions');
ok(/进行中 1/.test(used.agent.note) && /失败 1/.test(used.agent.note) && /中断 1/.test(used.agent.note) && /工程任务 2、本体调查 1/.test(used.agent.note), used.agent.note);
same([used.training.value, used.training.unit], ['1', '轮改进'], 'the rounds of improvement');
ok(/进行中 0，已采纳 1/.test(used.training.note) && /1 个版本写明了训练出处/.test(used.training.note) && /共 2,048 步/.test(used.training.note), used.training.note);

// ---- the rows
same(cs.csFilterRows(ROWS, '').length, 6, 'no chip: every row');
same(cs.csFilterRows(ROWS, 'inference').map(r => r.id), ['s-a'], 'a session without usage is not a model call');
same(cs.csFilterRows(ROWS, 'agent').map(r => r.id), ['s-b', 's-a'], 'every session is the 工程 Agent\'s');
same(cs.csFilterRows(ROWS, 'simulation').map(r => r.id), ['run-a', 'hube-1'], 'runs and evaluations in the simulation');
same(cs.csFilterRows(ROWS, 'training').map(r => r.id), ['hubv-1', 'hubr-1'], 'versions and rounds');
const view = Object.fromEntries(ROWS.map(r => [r.id, cs.csRowView(r)]));
same(view['s-a'], {category: '工程助手', title: '样机 · 本体调查', detail: '本体调查 · gpt-x', amount: '3.1 万 Tokens', tone: 'warn', status: '已中断'}, 'a session that used the model');
same([view['s-b'].amount, view['s-b'].status, view['s-b'].detail], ['没有上报用量', '失败', '工程任务 · 办公室巡检 · gpt-x'], 'a session the model service never answered');
same(view['run-a'], {category: '仿真运行', title: '仿真测试 · eval-1', detail: '仿真小鸭', amount: '18 秒', tone: 'good', status: '已完成'}, 'a simulated run');
same([view['hube-1'].status, view['hube-1'].tone, view['hube-1'].amount], ['9/10 通过', 'warn', '10 回合 · 41 秒'], 'an evaluation that did not pass every case');
same([view['hubr-1'].detail, view['hubr-1'].status], ['第 1 轮改进', '已采纳'], 'a round');
same([view['hubv-1'].amount, view['hubv-1'].status], ['2,048 步 · GPU', '已登记'], 'a version that says how it was trained');
same(cs.csRowView({type: 'run', categories: ['simulation'], kind: 'constructor', status: 'toString'}).status, '待核对', 'a state the page does not know is not looked up on the prototype');
same(cs.csRowView({type: 'round', status: 'training', number: 2}).status, '进行中', 'an open round');

// ---- the block
const loading = cs.csBody(null, '', '', false);
ok(count(loading, 'data-cs-card=') === 4 && /正在读取/.test(loading) && !/cs-records/.test(loading), 'before the first answer: four cards that say they are being read');
ok(/没有读到这台电脑上的使用记录/.test(cs.csBody(null, '', '', true)), 'an answer that did not come is said');
const blank = cs.csBody(NOTHING, '', '', false);
ok(/还没有使用记录/.test(blank) && /data-action="go-robots"/.test(blank), 'no record: the empty list offers a next step');
const full = cs.csBody(USED, '', '', false);
ok(count(full, 'data-cs-row=') === 6 && count(full, 'data-action="cs-filter"') === cs.CS_FILTERS.length, 'every row and every chip');
ok(/data-id="" aria-pressed="true"/.test(full) && count(full, 'aria-pressed="true"') === 1, 'the chosen chip is marked');
ok(!/cs-models/.test(full), 'the split by model belongs to 大模型调用');
const calls = cs.csBody(USED, 'inference', '', false);
ok(/cs-models/.test(calls) && /gpt-x/.test(calls) && count(calls, 'data-cs-row=') === 1, 'under 大模型调用: the split by model and its rows');
const nothingHere = cs.csBody({...USED, records: ROWS.filter(r => r.type !== 'run' && r.type !== 'evaluation')}, 'simulation', '', false);
ok(/这个分类还没有记录/.test(nothingHere) && /data-action="cs-filter"/.test(nothingHere), 'a chip with no rows offers the way back');
const staleBlock = cs.csBody(USED, '', '', true);
ok(/刚才没有读到最新的使用记录/.test(staleBlock) && count(staleBlock, 'data-cs-row=') === 6, 'a round that failed is said above the figures read before');
ok(!/刚才没有读到/.test(full), 'nothing is said while the rounds answer');
const cut = cs.csBody({...USED, records_total: 420}, '', '', false);
ok(/共 420 条，这里列出最近的 6 条/.test(cut), 'a list that was cut says so');
const evil = '<img src=x onerror=alert(1)>';
const unsafe = cs.csBody({...USED, inference: {...USED.inference, models: [{model: evil, sessions: 1, tokens: 5}]},
  records: [{...ROWS[5], name: evil, model: evil, task: evil}, {...ROWS[1], target: evil, robot: evil}, {...ROWS[0], model_name: evil, label: evil, device: evil}]}, 'inference', '', false) +
  cs.csBody({...USED, records: [{...ROWS[1], target: evil, robot: evil, kind: evil}, {...ROWS[0], model_name: evil, label: evil, device: evil}]}, '', evil, false);
ok(!unsafe.includes('<img'), 'names typed by a person or reported by a device are escaped');

console.log(`compute_stats_logic: ${checks} checks passed`);
