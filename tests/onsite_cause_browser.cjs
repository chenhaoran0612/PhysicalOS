// Browser acceptance for issue #105: a failed on-site test says why at the top of its report and in the
// delivery checklist, and the report dialogs have nothing lying on top of each other.
//   node tests/onsite_cause_browser.cjs <fixture-config.json> [screenshot-dir]
// Fixture: tests/onsite_cause_browser_fixture.py (ux01's: a fresh state directory; NEUXMIND_MAIL_DEV_ECHO=1).
// BRAIN_BROWSER=webkit runs it on WebKit, the engine of the desktop app.
// The records are planted in the page's state (a real on-site test needs a robot), the dialogs are the real ones.
const engine = require(process.env.BRAIN_PLAYWRIGHT_MODULE || 'playwright')[process.env.BRAIN_BROWSER || 'chromium'];
const {gateSignIn} = require('./gate_helper.cjs');
const crypto = require('crypto');
const fs = require('fs');
const path = require('path');

const REASON = '第 11 步「没电了，又满了」没做完：舵机太热：75 °C，等降到 75 °C 以下再动';

(async () => {
  const cfg = JSON.parse(fs.readFileSync(process.argv[2] || process.env.BRAIN_QA_CONFIG || '/tmp/neuxmind-ux01-qa.json'));
  const shots = process.argv[3] || 'artifacts';
  fs.mkdirSync(shots, {recursive: true});
  const browser = await engine.launch(engine.name() === 'chromium' ? {executablePath: process.env.BRAIN_CHROMIUM_PATH} : {});
  const context = await browser.newContext({viewport: {width: 1440, height: 1000}});
  const page = await context.newPage(), errors = [];
  page.on('pageerror', e => errors.push(e.message));
  const check = (condition, message) => { if (!condition) throw Error(message); };
  const shot = name => page.screenshot({path: path.join(shots, `${engine.name()}-${name}.png`)});

  await page.goto(cfg.url);
  await gateSignIn(page, {name: '现场原因验收', email: `onsite-${Date.now()}@example.test`,
                          password: 'Pw1' + crypto.randomBytes(9).toString('hex')});
  await page.locator('#navigation').waitFor();

  // The records of 2026-12-04 in their real shape: 14 steps, ten done, the eleventh refused by the servo check.
  await page.evaluate(() => {
    const names = ['起身', '东张西望', '向前走', '左转', '坐下起立', '右脚踢', '弯腰捡', '醉鸭不倒', '假动作点球', '单脚探水',
      '没电了，又满了', '闪身步', '地板舞定格', '休息'];
    const home = projectId, at = new Date().toISOString();
    const hot = 'ActionFailed: policy.run 失败：这个动作没有做完：舵机太热：75 °C，等降到 75 °C 以下再动';
    const planted = {
      skills: names.map((name, i) => ({id: `oc-skill-${i + 1}`, name, project_id: home})),
      applications: [{id: 'oc-app', name: '小黄鸭演出', version: '1.2', project_id: home, robot_id: 'oc-robot', steps: names.map((_, i) =>
        ({skill_id: `oc-skill-${i + 1}`, requires: ['policy.run'], model_digests: {}, parameters: {}, timeout_s: 120,
          success_condition: '做完', stop_condition: '摔倒'}))}],
      robots: [{id: 'oc-robot', name: '真机', project_id: home, capabilities: []}],
      evaluations: [
        {id: 'oc-onsite', scope: 'onsite', passed: false, project_id: home, application_id: 'oc-app', robot_id: 'oc-robot', created_at: at,
         evidence_ref: 'runtime://device-x/runs/run-1', details: {passed: false, status: 'failed', error: hot.replace('ActionFailed: ', ''),
           cases: names.slice(0, 11).map((_, i) => ({name: `步骤 ${i + 1} wonderduck.s${i + 1}@1.0.0`, passed: i < 10, detail: i < 10 ? '完成' : hot})),
           precheck: names.map((_, i) => ({name: `步骤 ${i + 1} 技能已安装`, passed: true, detail: 'digest=x'}))}},
        {id: 'oc-static', scope: 'static', passed: true, project_id: home, application_id: 'oc-app', robot_id: 'oc-robot', created_at: at,
         cases: [{name: '机器人已建立协议连接', passed: true, detail: 'ok'}]}],
    };
    for (const [kind, list] of Object.entries(planted)) state[kind] = [...(state[kind] || []), ...list];
  });

  // What lies on what in the open dialog: every pair of the body's direct children must not overlap.
  const overlaps = () => page.evaluate(() => {
    const body = document.querySelector('#dialog[open] .dialog-body');
    const boxes = [...body.children].filter(e => e.offsetParent !== null).map(e => [e, e.getBoundingClientRect()]);
    const out = [];
    for (let i = 1; i < boxes.length; i += 1) {
      const [a, ra] = boxes[i - 1], [b, rb] = boxes[i];
      if (rb.top < ra.bottom - 0.5) out.push(`${a.tagName}.${a.className} / ${b.tagName}.${b.className}: ${ra.bottom - rb.top}px`);
    }
    return out;
  });

  // 1. The on-site report: the reason on top, folds closed, the button under them, nothing overlapping.
  await page.evaluate(() => action('deliver-report', 'oc-onsite'));
  await page.locator('#dialog[open] .oc-line').waitFor();
  const report = await page.evaluate(() => {
    const d = document.querySelector('#dialog[open]');
    return {line: d.querySelector('.oc-line').textContent, facts: d.querySelector('.oc-facts').textContent,
      title: d.querySelector('.dialog-head h2').textContent, folds: [...d.querySelectorAll('details.oc-fold')].map(x => x.open),
      evidenceShown: [...d.querySelectorAll('.dialog-body > :not(details)')].some(e => e.textContent.includes('runtime://'))};
  });
  check(report.title === '现场测试报告', `title: ${report.title}`);
  check(report.line === REASON, `reason line: ${report.line}`);
  check(report.facts.includes('完成 10/14 步') && report.facts.includes('3 步没有运行'), `facts: ${report.facts}`);
  check(report.folds.length === 2 && report.folds.every(open => !open), `folds: ${report.folds}`);
  check(!report.evidenceShown, 'the evidence address is only in the folded report');
  check((await overlaps()).length === 0, `report overlaps: ${await overlaps()}`);
  await shot('1-report');
  for (const fold of ['每一步的结果', '完整报告与设备记录']) {
    await page.locator('#dialog[open] summary', {hasText: fold}).click();
    check((await overlaps()).length === 0, `report overlaps with 「${fold}」 open: ${await overlaps()}`);
  }
  const steps = await page.locator('#dialog[open] .oc-steps li').allTextContents();
  check(steps.length === 14 && steps[10].includes('舵机太热') && steps[11].includes('没有运行'), `steps: ${steps.join(' | ')}`);
  await shot('2-report-open');

  // 2. The other reports keep their dialog; the folded report no longer slides under the button.
  await page.evaluate(() => action('deliver-report', 'oc-static'));
  await page.locator('#dialog[open] .dialog-head h2', {hasText: '应用配置检查'}).waitFor();
  check((await overlaps()).length === 0, `static report overlaps: ${await overlaps()}`);
  await shot('3-static-report');

  // 3. The delivery checklist says the same reason; the stage labels have no box drawn over them.
  await page.evaluate(() => {
    const at = new Date().toISOString(), report = find('evaluations', 'oc-onsite'), app = find('applications', 'oc-app');
    window.deliveryRead = async () => ({application: app, robot: {id: 'oc-robot', name: '真机', simulated: false},
      robots: [{id: 'oc-robot', name: '真机', simulated: false}], checks: [{name: '机器人已建立协议连接', passed: true, detail: 'ok'}],
      prepared: true, static_report: find('evaluations', 'oc-static'), onsite_report: report, unresolved_onsite: null,
      onsite_running: null, release: null, operations: [], next_step: 'onsite', can_test: true, can_publish: false,
      can_start: false, can_stop: false, estop: {latched: false}, simulation_report: null, simulation_notice: null, at});
    return deliveryOpen('oc-app');
  });
  await page.locator('#dialog[open] .plan-review h3', {hasText: '现场测试未通过'}).waitFor();
  const checklist = await page.evaluate(() => {
    const d = document.querySelector('#dialog[open]');
    const labels = [...d.querySelectorAll('.delivery-stages b')].map(b => ({text: b.textContent, bg: getComputedStyle(b).backgroundColor}));
    return {text: d.querySelector('.plan-review p').textContent, labels};
  });
  check(checklist.text.startsWith(REASON + '。'), `checklist: ${checklist.text}`);
  check(checklist.labels.every(l => ['rgba(0, 0, 0, 0)', 'transparent'].includes(l.bg)), `stage labels: ${JSON.stringify(checklist.labels)}`);
  await shot('4-checklist');

  check(errors.length === 0, `page errors: ${errors.join('; ')}`);
  await browser.close();
  console.log(`onsite_cause_browser (${engine.name()}): report, static report, checklist OK`);
})().catch(error => { console.error(error); process.exit(1); });
