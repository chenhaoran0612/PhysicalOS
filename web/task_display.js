'use strict';
// A saved task seen as a system: never infer live telemetry from a stored record.
const TD_PHASES = Object.freeze([
  ['系统总览', '一个任务，连接整个系统', '本体、应用、技能与执行证据'],
  ['能力编排', '让能力成为应用', '查看这个任务绑定的应用与技能'],
  ['数字场景', '在环境中理解任务', '任务已保存的仿真环境'],
  ['执行证据', '每次执行，都有来处', '历史结果与当前配置分别展示'],
]);
const tdEscape = value => String(value ?? '').replace(/[&<>"']/g,
  c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const tdNumber = value => typeof value === 'number' && Number.isFinite(value) && value >= 0;
const tdTime = value => {
  if (!value) return '时间未记录';
  const parsed = new Date(typeof value === 'number' ? value * 1000 : value);
  return Number.isFinite(parsed.getTime()) ? parsed.toLocaleString('zh-CN', {hour12: false}) : '时间未记录';
};

function tdFacts(st, task, simView, summaries) {
  if (!task) return {apps: [], skills: [], entries: [], latest: null, robot: null, environment: null};
  const view = simView?.task?.id === task.id ? simView : null;
  const apps = taBound(st, task);
  const ids = [...new Set(apps.flatMap(app => (app.steps || []).map(step => step.skill_id)).filter(Boolean))];
  const skills = ids.map(id => {
    const saved = (view?.skills || []).find(skill => skill.id === id);
    const registered = (st.skills || []).find(skill => skill.id === id);
    return {id, title: saved?.title || registered?.name || id};
  });
  const environments = (view?.skills || []).filter(s => s.environment && !s.environment.stale);
  const selected = environments.find(s => s.id === view?.active_skill_id && s.environment.preview) ||
    environments.find(s => s.environment.preview) || environments[0];
  const all = rbEntries(st, summaries || []);
  const linked = new Set(view?.operation_ids || []);
  const entries = all.filter(e => (e.tasks.some(t => t.id === task.id) || linked.has(e.id)) &&
    ['skill_run', 'onsite', 'start', 'report'].includes(e.kind));
  const explicit = (st.robots || []).find(robot => robot.id === task.robot_id);
  const robot = explicit || (task.robot_id ? null :
    (st.robots || []).find(r => r.id === view?.robot?.id) || view?.robot || null);
  return {apps, skills, entries, latest: entries[0] || null, robot, environment: selected?.environment || null,
    environmentSkill: selected?.title || selected?.id || '', view};
}

function tdControl(label, control, extra = '') {
  return `<button type="button" data-td-control="${control}" ${extra}>${tdEscape(label)}</button>`;
}

function tdToolbar(st, task, options) {
  return `<header class="td-toolbar"><div class="td-brand"><span class="td-brand-mark">A</span>` +
    `<span>AgentOS<small>FOR PHYSICAL AGENT</small></span><span class="td-page-label">任务大屏</span></div>` +
    `<div class="td-controls"><label class="td-picker">展示任务<select data-native data-td-task aria-label="展示任务">` +
    (st.projects || []).map(p => `<option value="${tdEscape(p.id)}"${task?.id === p.id ? ' selected' : ''}>${tdEscape(p.name)}</option>`).join('') +
    `</select></label>${tdControl(options.cycling ? '暂停轮播' : '自动轮播', 'cycle', `aria-pressed="${Boolean(options.cycling)}"`)}` +
    `${tdControl('刷新', 'refresh', options.loading ? 'disabled' : '')}` +
    `${tdControl(options.presenting ? '退出大屏' : '沉浸展示', 'present', `aria-pressed="${Boolean(options.presenting)}"`)}</div></header>`;
}

function tdSystem(facts, st, task) {
  const sessions = (st.agent_sessions || []).filter(s => s.project_id === task.id);
  const jobs = (st.jobs || []).filter(j => j.project_id === task.id);
  const robot = facts.robot;
  const product = robot?.product || facts.view?.product;
  return `<aside class="td-system" aria-label="任务的系统关系"><div class="td-section-label">SYSTEM CONNECTIONS</div>` +
    `<section class="td-module" data-td-module="0"><span class="td-index">01 / WORKSPACE</span><h2>工作台</h2>` +
    `<p>${facts.apps.length} 个绑定应用 · ${sessions.length} 次工程会话</p><span class="td-connection">任务与能力配置</span></section>` +
    `<section class="td-module" data-td-module="1"><span class="td-index">02 / RESOURCES</span><h2>模型与计算</h2>` +
    `<p>${jobs.length ? `${jobs.length} 条任务作业记录` : '暂无关联作业记录'}</p>` +
    `<span class="td-connection">训练 · 仿真 · 评测，按需接入</span></section>` +
    `<section class="td-module" data-td-module="2"><span class="td-index">03 / ROBOT EDGE</span><h2>${tdEscape(robot?.name || '未指定机器人')}</h2>` +
    `<p>${tdEscape(product ? [product.vendor, product.model].filter(Boolean).join(' ') : '本体信息未记录')}</p>` +
    `<span class="td-connection">${robot ? (rbIsSim(robot) || robot.simulated ? '仿真本体' : '任务绑定本体') : '等待任务关联'}</span></section>` +
    `<p class="td-system-note">系统关系展示 · 非实时通信状态</p></aside>`;
}

function tdStage(facts) {
  const env = facts.environment;
  const picture = env?.preview && env.scene_id;
  const count = env?.item_count ?? env?.lines?.length;
  return `<section class="td-stage" aria-label="数字场景"><div class="td-stage-heading"><span>场景 / ENVIRONMENT</span>` +
    `<span class="td-tag">${picture ? '已保存环境' : '暂无场景预览'}</span></div>` +
    `<div class="td-scene">${picture ? `<img class="td-scene-image" alt="任务已保存的仿真环境" draggable="false" ` +
      `src="/api/sim/mujoco/preview?id=${encodeURIComponent(env.scene_id)}">` :
      `<div class="td-scene-empty"><div class="td-wire-cube" aria-hidden="true"></div><h2>${env ? '场景尚无预览' : '等待数字场景'}</h2>` +
      `<p>在任务的仿真试运行中保存环境后，这里会展示对应场景。</p></div>`}` +
    `<div class="td-image-error" role="status" hidden>场景预览暂时无法读取，请刷新重试。</div></div>` +
    `<div class="td-scene-caption"><div><b>${tdEscape(facts.environmentSkill || '任务仿真环境')}</b>` +
    `<p>${tdEscape(env?.summary || '尚未保存环境描述')}</p></div>` +
    `<span>${env ? `${tdNumber(count) ? count : '—'}<small>环境描述项</small>` : '—'}</span></div>` +
    `<div class="td-scene-foot">${env?.built_at ? `保存于 ${tdEscape(tdTime(env.built_at))}` : '当前保存的场景'}<span>静态预览 · 非实时画面</span></div></section>`;
}

function tdEvidence(facts) {
  const latest = facts.latest;
  const recordType = latest ? (latest.sim ? '历史仿真记录' : '历史执行记录') : '暂无执行记录';
  const duration = latest && tdNumber(latest.duration_s) ? rbDuration(latest.duration_s) : '—';
  const distance = latest && tdNumber(latest.distance_m) ? `${latest.distance_m.toFixed(2)} 米` : '—';
  const status = latest?.status?.text || '尚无结果';
  return `<aside class="td-evidence" aria-label="执行证据"><div class="td-section-label">EXECUTION EVIDENCE</div>` +
    `<span class="td-tag">${recordType}</span><h2 class="td-result" data-result="${tdEscape(latest?.status?.key || 'none')}">${tdEscape(status)}</h2>` +
    `<p class="td-record-title">${tdEscape(latest?.subject || latest?.name || '这个任务还没有保存运行结果')}</p>` +
    `<dl class="td-metrics"><div><dt>记录耗时</dt><dd>${tdEscape(duration)}</dd></div><div><dt>记录里程</dt><dd>${distance}</dd></div>` +
    `<div><dt>采样点</dt><dd>${latest?.collected && tdNumber(latest.samples) ? latest.samples : '—'}</dd></div></dl>` +
    `<p class="td-record-time">${latest ? tdEscape(tdTime(latest.at)) : '完成仿真或测试后可查看'}</p>` +
    `<p class="td-record-note">${latest ? '结果属于历史版本；未核对与当前场景、配置一致。' : '仅显示已保存的结果。'}</p>` +
    `<details class="td-history"><summary>任务记录 <span>${facts.entries.length}</span></summary><ol>` +
    facts.entries.slice(0, 8).map(e => `<li><b>${tdEscape(e.subject || e.name)}</b><span>${e.sim ? '仿真' : '执行'} · ${tdEscape(e.status.text)}</span>` +
      `<time>${tdEscape(tdTime(e.at))}</time></li>`).join('') + `</ol></details></aside>`;
}

function tdCapabilities(facts) {
  return `<section class="td-capabilities" aria-label="应用与技能"><div class="td-cap-title"><span class="td-section-label">CAPABILITY COMPOSITION</span>` +
    `<h2>应用与技能</h2></div><div class="td-apps">${facts.apps.length ? facts.apps.map(app =>
      `<div class="td-app"><b>${tdEscape(app.name)}</b><span>v${tdEscape(app.version || '—')} · ${(app.steps || []).length} 步</span></div>`).join('') :
      '<p>暂无绑定应用</p>'}</div><div class="td-skill-list">${facts.skills.length ? facts.skills.map(skill =>
      `<span class="td-skill">${tdEscape(skill.title)}</span>`).join('') : '<p>暂无关联技能</p>'}</div></section>`;
}

function tdMarkup(st, task, simView, summaries, options = {}) {
  const phase = Number.isInteger(options.phase) ? TD_PHASES[options.phase] || TD_PHASES[0] : TD_PHASES[0];
  const toolbar = tdToolbar(st, task, options);
  if (!task) return `<div class="td-display">${toolbar}<div class="td-empty"><span class="td-section-label">TASK DISPLAY</span>` +
    '<h1>从一个任务，看见整个系统</h1><p>还没有可展示的任务。请先在工作台创建任务。</p><a href="#overview">返回工作台</a></div></div>';
  const facts = tdFacts(st, task, simView, summaries);
  return `<div class="td-display${options.loading ? ' td-loading' : ''}" data-phase="${options.phase || 0}" data-cycling="${Boolean(options.cycling)}">` +
    toolbar + `<div class="td-intro"><div><span class="td-section-label">TASK / SYSTEM VIEW</span><h1>${tdEscape(task.name)}</h1>` +
    `<p class="td-objective">${tdEscape(task.objective)}</p></div><a href="#task" class="td-back">返回任务</a></div>` +
    (options.error ? `<div class="td-error" role="alert">${tdEscape(options.error)} · ${simView ? '保留上次读取的数据' : '可点击刷新重试'}</div>` : '') +
    (options.loading && !simView ? '<div class="td-loading-label" role="status">正在读取任务快照…</div>' : '') +
    `<div class="td-focus"><span data-td-phase-count>0${(options.phase || 0) + 1} / 04</span><div><h2 data-td-phase-title>${phase[1]}</h2>` +
    `<p data-td-phase-note>${phase[2]}</p></div><span class="td-focus-line" aria-hidden="true"></span></div>` +
    `<div class="td-layout">${tdSystem(facts, st, task)}${tdStage(facts)}${tdEvidence(facts)}</div>` + tdCapabilities(facts) +
    `<footer class="td-footer"><nav aria-label="展示视角">${TD_PHASES.map((p, i) =>
      `<button type="button" data-td-phase="${i}" aria-pressed="${i === (options.phase || 0)}"><span>0${i + 1}</span>${p[0]}</button>`).join('')}</nav>` +
    `<span class="td-freshness">${options.updatedAt ? `本机快照 · ${tdEscape(tdTime(options.updatedAt))}` : '本机已保存数据'}</span></footer></div>`;
}
