'use strict';
// Issue #105: an on-site test report says in one line why it did not pass — which step, which skill, what
// went wrong — in the report dialog and in the delivery checklist (web/delivery.js calls these two places).
// The device keeps a step's outcome in details.cases ("步骤 N <skill>@<version>"), the reason in the case's
// detail or in details.error, behind technical prefixes ("ActionFailed: policy.run 失败：这个动作没有做完：…").

const OC_PREFIXES = [/^[A-Z][A-Za-z]*(?:Error|Failed|Exception|Rejected|Interrupted|Fault|Problem|Stopped):\s*/,
  /^[a-z_][\w.]* (?:失败|被取消)：/, /^这个动作没有做完：/];

// The reason as a person reads it: technical prefixes off, no trailing full stop.
function ocClean(text) {
  let s = String(text || '').trim(), before;
  do { before = s; for (const p of OC_PREFIXES) s = s.replace(p, '').trim(); } while (s !== before);
  return s.replace(/[。.]+$/, '');
}

// Every step of the report's application: [{n, name, state: 'pass'|'fail'|'skip', detail}].
function ocSteps(r) {
  const d = r.details || {}, cases = d.cases || r.cases || [], app = find('applications', r.application_id);
  const planned = (app && app.steps) || [], seen = new Map();
  cases.forEach((c, i) => {
    const m = /^步骤\s*(\d+)\s+([^@\s]+)/.exec(c.name || ''), n = m ? Number(m[1]) : i + 1;
    seen.set(n, {passed: !!c.passed, detail: ocClean(c.detail), ref: m ? m[2] : String(c.name || '')});
  });
  const count = Math.max(planned.length, ...seen.keys(), 0), out = [];
  for (let n = 1; n <= count; n += 1) {
    const step = planned[n - 1], got = seen.get(n);
    const name = step ? named('skills', step.skill_id) : (got ? got.ref : `第 ${n} 步`);
    out.push({n, name, state: got ? (got.passed ? 'pass' : 'fail') : 'skip', detail: got && !got.passed ? got.detail : ''});
  }
  return out;
}

// {passed, done, total, notRun, failed: step|null, reason}
function onsiteCause(r) {
  const d = r.details || {}, steps = ocSteps(r), failed = steps.find(s => s.state === 'fail') || null;
  const pre = (d.precheck || []).find(c => !c.passed);
  let reason = failed ? failed.detail : '';
  if (!reason && pre) reason = `运行前检查没通过：${pre.name}${pre.detail ? '，' + ocClean(pre.detail) : ''}`;
  if (!reason) reason = ocClean(d.error || r.error);
  return {passed: !!r.passed, done: steps.filter(s => s.state === 'pass').length, total: steps.length,
    notRun: steps.filter(s => s.state === 'skip').length, failed, reason};
}

// One sentence (plain text): what happened.
function onsiteCauseText(c) {
  if (c.passed) return `${c.total} 步全部完成`;
  const why = c.reason || '设备没有说明原因';
  return c.failed ? `第 ${c.failed.n} 步「${c.failed.name}」没做完：${why}` : why;
}

// The delivery checklist's explanation under 「现场测试未通过」 (HTML).
function onsiteFailedExplanation(r) {
  return `${h(onsiteCauseText(onsiteCause(r)))}。修复后重新测试，在此之前不能发布或启动。`;
}

function onsiteReportDialog(r) {
  const c = onsiteCause(r), app = find('applications', r.application_id);
  const facts = [date(r.created_at), named('robots', r.robot_id), `完成 ${c.done}/${c.total} 步`]
    .concat(c.notRun && !c.passed ? [`${c.notRun} 步没有运行`] : []);
  const mark = {pass: '✓', fail: '✗', skip: '–'}, word = {pass: '', fail: '', skip: '没有运行'};
  const steps = ocSteps(r).map(s => `<li class="oc-${s.state}"><span>${mark[s.state]}</span><b>${s.n}. ${h(s.name)}</b>` +
    `${s.detail || word[s.state] ? `<em>${h(s.detail || word[s.state])}</em>` : ''}</li>`).join('');
  return dialog('现场测试报告', h(app ? `${app.name} · ${app.version}` : named('applications', r.application_id)),
    `<div class="dialog-body delivery-detail oc-report">` +
    `<section class="oc-cause oc-${c.passed ? 'passed' : 'failed'}">${badge(c.passed ? '通过' : '未通过', c.passed ? 'good' : 'warn')}` +
    `<p class="oc-line">${h(onsiteCauseText(c))}</p><p class="oc-facts">${facts.map(h).join(' · ')}</p></section>` +
    `<details class="oc-fold"><summary>每一步的结果</summary><ol class="oc-steps">${steps}</ol></details>` +
    `<details class="oc-fold"><summary>完整报告与设备记录</summary>${json(r)}</details>` +
    `<div class="button-row oc-actions">${button('返回应用交付清单', 'deliver-open', '', r.application_id)}</div></div>`);
}
