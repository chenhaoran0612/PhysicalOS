// Pure-logic checks of web/onsite_cause.js (issue #105): a failed on-site test says in one line which step
// did not finish and why; the device's technical prefixes are taken off; names are escaped.
//   node tests/onsite_cause_logic.cjs
const {readFileSync} = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');

// Helpers of web/app.js, written as they are there.
const escapes = {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'};
const h = v => String(v ?? '').replace(/[&<>"']/g, c => escapes[c]);
const button = (text, action, cls = '', id = '') => `<button type="button" class="button ${cls}" data-action="${action}" ${id ? `data-id="${h(id)}"` : ''}>${text}</button>`;
const badge = (text, cls = '') => `<span class="status ${cls}"><i class="dot"></i>${h(text)}</span>`;
const json = v => `<pre>${h(JSON.stringify(v))}</pre>`;
const date = v => (v ? 'DATE' : '—');
const shown = [];
const NAMES = ['起身', '东张西望', '向前走', '左转', '坐下起立', '右脚踢', '弯腰捡', '醉鸭不倒', '假动作点球', '单脚探水',
  '没电了，又满了', '闪身步', '地板舞定格', '休息'];
const state = {
  applications: [{id: 'app-1', name: '小黄鸭演出', version: '1.2', steps: NAMES.map((_, i) => ({skill_id: `skill-${i + 1}`}))}],
  skills: NAMES.map((name, i) => ({id: `skill-${i + 1}`, name})),
  robots: [{id: 'robot-1', name: '真机'}],
};
const sandbox = {h, button, badge, json, date, state, dialog: (...args) => shown.push(args)};
sandbox.find = (k, id) => state[k].find(x => x.id === id);
sandbox.named = (k, id) => sandbox.find(k, id)?.name || id;
vm.createContext(sandbox);
const page = vm.runInContext(readFileSync('web/onsite_cause.js', 'utf8') +
  '\n;({ocClean, ocSteps, onsiteCause, onsiteCauseText, onsiteFailedExplanation, onsiteReportDialog})', sandbox);

let checks = 0;
const same = (actual, expected, what) => { assert.deepEqual(JSON.parse(JSON.stringify(actual)), expected, what); checks += 1; };
const ok = (condition, what) => { assert.ok(condition, what); checks += 1; };

const HOT = 'ActionFailed: policy.run 失败：这个动作没有做完：舵机太热：75 °C，等降到 75 °C 以下再动';
// The shape of the report of 2026-12-04: ten steps done, the eleventh refused by the servo check.
const failed = {
  id: 'onsite-report-x', scope: 'onsite', passed: false, application_id: 'app-1', robot_id: 'robot-1', created_at: '2026-12-04T12:25:10Z',
  evidence_ref: 'runtime://device-x/runs/run-1',
  details: {passed: false, status: 'failed', error: 'policy.run 失败：这个动作没有做完：舵机太热：75 °C，等降到 75 °C 以下再动',
    cases: NAMES.slice(0, 11).map((_, i) => ({name: `步骤 ${i + 1} wonderduck.s${i + 1}@1.0.0`, passed: i < 10, detail: i < 10 ? '完成' : HOT})),
    precheck: [{name: '应用摘要一致', passed: true, detail: '摘要校验通过'}]},
};

// 1. The prefixes come off, the reason stays whole (its own colon included).
same(page.ocClean(HOT), '舵机太热：75 °C，等降到 75 °C 以下再动', 'technical prefixes are taken off');
same(page.ocClean('SafetyRejected: 速度超过上限。'), '速度超过上限', 'any *Rejected class name, and the trailing stop');
same(page.ocClean('http://x 不可达'), 'http://x 不可达', 'a lower-case word with a colon is not a class name');

// 2. The failed step, by its name in the application, and the steps that never ran.
const cause = page.onsiteCause(failed);
same([cause.passed, cause.done, cause.total, cause.notRun, cause.failed.n, cause.failed.name], [false, 10, 14, 3, 11, '没电了，又满了'], 'step 11 of 14');
same(page.onsiteCauseText(cause), '第 11 步「没电了，又满了」没做完：舵机太热：75 °C，等降到 75 °C 以下再动', 'one sentence');
same(page.ocSteps(failed).map(s => s.state[0]).join(''), 'pppppppppp' + 'f' + 'sss', '10 done, 1 failed, 3 not run');
ok(page.onsiteFailedExplanation(failed).startsWith('第 11 步「没电了，又满了」没做完：舵机太热'), 'the checklist says it too');

// 3. A precheck refusal, an error without steps, a pass.
const pre = {...failed, details: {passed: false, cases: [], precheck: [{name: '步骤 3（wonderduck.walk） 技能已安装', passed: false, detail: '没有安装'}]}};
same(page.onsiteCauseText(page.onsiteCause(pre)), '运行前检查没通过：步骤 3（wonderduck.walk） 技能已安装，没有安装', 'precheck');
const lost = {...failed, details: {passed: false, error: 'RuntimeError: 设备没有返回结果'}};
same(page.onsiteCauseText(page.onsiteCause(lost)), '设备没有返回结果', 'an error only');
const passed = {...failed, passed: true, details: {passed: true, cases: NAMES.map((_, i) => ({name: `步骤 ${i + 1} s@1`, passed: true, detail: '完成'}))}};
same(page.onsiteCauseText(page.onsiteCause(passed)), '14 步全部完成', 'a pass');

// 4. Names are escaped wherever they are drawn.
state.skills[10].name = '<img src=x onerror=1>';
ok(!page.onsiteFailedExplanation(failed).includes('<img'), 'checklist text escaped');
page.onsiteReportDialog(failed);
const [title, sub, body] = shown.at(-1);
ok(!body.includes('<img'), 'dialog escaped');
same(title, '现场测试报告', 'title');
same(sub, '小黄鸭演出 · 1.2', 'application and version under the title');

// 5. The dialog: the reason first; the steps and the raw report folded; the button last (nothing under it).
ok(body.indexOf('oc-line') < body.indexOf('每一步的结果'), 'reason before the steps');
ok(body.indexOf('完整报告与设备记录') < body.indexOf('返回应用交付清单'), 'button after the folds');
ok(body.includes('完成 10/14 步') && body.includes('3 步没有运行'), 'counts under the reason');
ok(body.indexOf('runtime://') > body.indexOf('完整报告与设备记录'), 'the evidence address only in the folded raw report');

console.log(`onsite_cause_logic: ${checks} checks passed`);
