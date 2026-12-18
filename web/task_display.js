'use strict';
// A saved task seen as a system (issue #107, docs/TASK_DISPLAY.md): markup only, from the account's own
// records. Never infer live telemetry from a stored record.
const tdEscape = value => String(value ?? '').replace(/[&<>"']/g,
  c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const tdNumber = value => typeof value === 'number' && Number.isFinite(value) && value >= 0;
const tdTime = value => {
  if (!value) return '时间未记录';
  const parsed = new Date(typeof value === 'number' ? value * 1000 : value);
  return Number.isFinite(parsed.getTime()) ? parsed.toLocaleString('zh-CN', {hour12: false}) : '时间未记录';
};

function tdFacts(st, task, simView, summaries) {
  if (!task) return {apps: [], skills: [], models: [], entries: [], latest: null, robot: null, environment: null};
  const view = simView?.task?.id === task.id ? simView : null;
  const apps = taBound(st, task);
  const ids = [...new Set(apps.flatMap(app => (app.steps || []).map(step => step.skill_id)).filter(Boolean))];
  const skills = ids.map(id => {
    const saved = (view?.skills || []).find(skill => skill.id === id);
    const registered = (st.skills || []).find(skill => skill.id === id);
    return {id, title: saved?.title || registered?.name || id, entrypoint: registered?.entrypoint || '', model_ids: registered?.model_ids || []};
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
  const wanted = new Set(skills.flatMap(skill => skill.model_ids));
  const models = (st.models || []).filter(model => model && (wanted.has(model.id) || model.project_id === task.id));
  return {apps, skills, models, entries, latest: entries[0] || null, robot, environment: selected?.environment || null,
    environmentSkill: selected?.title || selected?.id || '', view};
}

// ---------------------------------------------------------------- the six acts (issue #107)
// One loop walks from the physical world to the system behind it. Names follow the product's three places
// of running: 工作台 (this Mac), 云端平台, 机器人端.
const TD_ACTS = Object.freeze([
  {key: 'world', label: '物理世界', title: '机器人，在真实空间里工作', note: '任务场景里的一次历史运行，按记录的路线回放', seconds: 16},
  {key: 'system', label: '系统全貌', title: '一个系统，三处运行', note: '工作台编排 · 云端平台供给 · 机器人端执行', seconds: 15},
  {key: 'ability', label: '能力构成', title: '能力，由应用、技能和模型组成', note: '这个任务绑定的应用，和应用调用的技能', seconds: 14},
  {key: 'verify', label: '验证', title: '每一次运行，都留下证据', note: '结果、耗时和里程来自保存的运行记录', seconds: 15},
  {key: 'edge', label: '端侧执行', title: '验证过的版本，在本体上执行', note: '仿真与真机的记录分开统计', seconds: 14},
  {key: 'evolve', label: '持续进化', title: '现场经验，回到下一个版本', note: '记录成为数据，数据进入训练、仿真与评测', seconds: 16},
]);
const TD_PHASES = TD_ACTS;        // the name the page's script used before the acts
const tdTwo = number => String(number).padStart(2, '0');
const tdCount = (list, task) => (list || []).filter(item => item && item.project_id === task.id).length;

function tdStats(facts, st, task) {
  // Every figure of the display, counted once from the account's own records.
  const runs = facts.entries.filter(e => ['skill_run', 'onsite', 'start'].includes(e.kind));
  const real = runs.filter(e => !e.sim), sim = runs.filter(e => e.sim);
  const passed = list => list.filter(e => e.status?.key === 'pass').length;
  return {runs: runs.length, sim: sim.length, real: real.length, simPassed: passed(sim), realPassed: passed(real),
    latestReal: real[0] || null, latestSim: sim[0] || null,
    collected: facts.entries.filter(e => e.collected && e.samples > 0).length,
    samples: facts.entries.reduce((sum, e) => sum + (e.collected && tdNumber(e.samples) ? e.samples : 0), 0),
    reports: facts.entries.filter(e => e.source === 'report' || e.report_id).length,
    sessions: tdCount(st.agent_sessions, task), jobs: tdCount(st.jobs, task), datasets: tdCount(st.datasets, task),
    models: facts.models.length, releases: tdCount(st.deployments, task),
    environments: (facts.view?.skills || []).filter(s => s.environment && !s.environment.stale).length};
}

function tdControl(label, control, extra = '') {
  return `<button type="button" data-td-control="${control}" ${extra}>${tdEscape(label)}</button>`;
}

function tdHead(st, task, options) {
  // The page's head as every page of the sidebar has it (web/page_titles.js); hidden while presenting.
  const title = typeof pageTitleMarkup === 'function' ? pageTitleMarkup('task-display') : '<div class="eyebrow">TASK DISPLAY</div><h1>任务大屏</h1>';
  return `<div class="page-head td-head"><div>${title}</div><div class="td-controls">` +
    `<label class="td-picker"><span>展示任务</span><select data-native data-td-task aria-label="展示任务">` +
    (st.projects || []).map(p => `<option value="${tdEscape(p.id)}"${task?.id === p.id ? ' selected' : ''}>${tdEscape(p.name)}</option>`).join('') +
    `</select></label>${tdControl(options.cycling ? '暂停循环' : '自动循环', 'cycle', `aria-pressed="${Boolean(options.cycling)}"`)}` +
    `${tdControl('刷新', 'refresh', options.loading ? 'disabled' : '')}${tdControl('全屏展示', 'present', 'class="td-primary"')}</div></div>`;
}

function tdBrand(task) {
  return `<header class="td-top"><div class="td-brand"><span class="td-brand-mark" aria-hidden="true">A</span>` +
    `<span>AgentOS<small>FOR PHYSICAL AGENT</small></span></div>` +
    `<div class="td-task"><small>TASK</small><b>${tdEscape(task.name)}</b></div>` +
    `<div class="td-top-controls">${tdControl('退出全屏', 'present')}</div></header>`;
}

function tdPictureNote(clip, facts) {
  // What the middle of the display says when it has no moving picture (yet).
  if (clip?.state === 'rendering') {
    const share = clip.total > 0 ? Math.round(100 * clip.done / clip.total) : 0;
    return `<div class="td-wait" role="status"><span class="td-wait-ring" aria-hidden="true"></span><h2>正在准备回放画面</h2>` +
      `<p>把保存的运行记录在任务场景里重新画一遍，约十几秒${share ? ` · ${share}%` : ''}</p></div>`;
  }
  if (clip?.state === 'failed') return `<div class="td-wait" role="alert"><h2>回放画面没有画出来</h2><p>${tdEscape(clip.error || '')}</p>` +
    `${tdControl('再试一次', 'retry')}</div>`;
  const still = facts.environment?.preview && facts.environment.scene_id;
  return (still ? `<img class="td-still" alt="任务已保存的仿真环境" draggable="false" src="/api/sim/mujoco/preview?id=${encodeURIComponent(facts.environment.scene_id)}">` : '') +
    `<div class="td-wait${still ? ' td-wait-low' : ''}" role="status"><h2>${still ? '静态场景 · 还没有可回放的运行' : '还没有场景画面'}</h2>` +
    `<p>${tdEscape(clip?.reason || '在「仿真试运行」里生成环境并运行一次，这里就会出现回放。')}</p></div>`;
}

function tdBadge(clip) {
  if (clip?.state !== 'ready') return '';
  const speed = tdNumber(clip.speed) && clip.speed > 1.05 ? ` · ${clip.speed.toFixed(1)} 倍速` : '';
  return `<div class="td-badge"><i aria-hidden="true"></i>${clip.simulated ? '历史仿真回放' : '历史运行回放'}${speed}<span>非实时画面</span></div>`;
}

function tdFigure(value, label, unit = '') {
  return `<div class="td-figure"><b>${tdEscape(value)}${unit ? `<small>${tdEscape(unit)}</small>` : ''}</b><span>${tdEscape(label)}</span></div>`;
}

function tdSystemPanel(facts, stats, st, task) {
  const robot = facts.robot, product = robot?.product || facts.view?.product;
  const model = product ? [product.vendor, product.model].filter(Boolean).join(' ') : '';
  const place = (index, en, zh, motto, lines) => `<section class="td-place" style="--i:${index}"><span class="td-index">${tdTwo(index + 1)} / ${en}</span>` +
    `<h3>${zh}</h3><p class="td-motto">${motto}</p><ul>${lines.map(line => `<li>${line}</li>`).join('')}</ul></section>`;
  const flow = (index, down, up) => `<div class="td-flow" style="--i:${index}" aria-hidden="true"><span>${down} →</span><span>← ${up}</span></div>`;
  return `<div class="td-panel td-panel-system" data-td-panel="system">` +
    place(0, 'WORKSPACE', '工作台', '连接 · 开发 · 交付', [`<b>${facts.apps.length}</b> 个绑定应用`, `<b>${stats.sessions}</b> 次工程会话`, `<b>${stats.environments}</b> 个保存的仿真环境`]) +
    flow(0, '作业配置 · 模型请求', '模型 · 产物 · 用量') +
    place(1, 'CLOUD PLATFORM', '云端平台', '模型 · 数据 · 计算', [stats.jobs ? `<b>${stats.jobs}</b> 条训练 / 仿真作业` : '这个任务还没有云端作业', stats.models ? `<b>${stats.models}</b> 个模型` : '模型按需接入']) +
    flow(1, '应用版本 · 技能包', '状态 · 报告 · 数据') +
    place(2, 'ROBOT EDGE', '机器人端', '感知 · 决策 · 执行', [tdEscape(robot?.name || '还没有指定机器人'), tdEscape(model || '本体信息未记录'),
      robot ? (rbIsSim(robot) || robot.simulated ? '仿真本体' : '真机本体') : '等待任务关联']) +
    `<p class="td-panel-note">系统关系示意 · 数字来自这个任务的保存记录 · 非实时通信状态</p></div>`;
}

function tdAbilityPanel(facts, stats) {
  const column = (index, en, zh, items, empty) => `<section class="td-column" style="--i:${index}"><span class="td-index">${en}</span><h3>${zh}<em>${items.length}</em></h3>` +
    (items.length ? `<ul>${items.slice(0, 6).map(item => `<li><b>${tdEscape(item[0])}</b>${item[1] ? `<span>${tdEscape(item[1])}</span>` : ''}</li>`).join('')}</ul>` +
      (items.length > 6 ? `<p class="td-more">另有 ${items.length - 6} 项</p>` : '') : `<p class="td-none">${empty}</p>`) + `</section>`;
  return `<div class="td-panel td-panel-ability" data-td-panel="ability">` +
    column(0, 'APPLICATION', '应用', facts.apps.map(app => [app.name, `v${app.version || '—'} · ${(app.steps || []).length} 步`]), '还没有绑定应用') +
    `<i class="td-arrow" style="--i:0" aria-hidden="true"></i>` +
    column(1, 'SKILL', '技能', facts.skills.map(skill => [skill.title, skill.entrypoint]), '应用还没有调用技能') +
    `<i class="td-arrow" style="--i:1" aria-hidden="true"></i>` +
    column(2, 'MODEL', '模型', (facts.models || []).map(model => [model.name || model.id, model.version || '']),
      '这些技能没有登记模型') + `</div>`;
}

function tdVerifyPanel(facts, stats, clip) {
  // The run on the picture when there is one, so that the numbers and the replay are the same run.
  const replayed = clip?.state === 'ready' ? facts.entries.find(e => e.id === clip.operation_id) : null;
  const latest = replayed || facts.latest;
  const duration = latest && tdNumber(latest.duration_s) ? rbDuration(latest.duration_s) : '—';
  const distance = latest && tdNumber(latest.distance_m) ? latest.distance_m.toFixed(1) : '—';
  return `<div class="td-panel td-panel-verify" data-td-panel="verify"><span class="td-index">${replayed ? '画面回放的这次运行' : '最近一次记录'} · ${latest ? (latest.sim ? '仿真' : '真机') : '暂无'}</span>` +
    `<h3 class="td-result" data-result="${tdEscape(latest?.status?.key || 'none')}">${tdEscape(latest?.status?.text || '还没有运行结果')}</h3>` +
    `<p class="td-record">${tdEscape(latest ? [latest.name, latest.subject].filter(Boolean).join(' · ') : '完成一次仿真或现场测试后，这里显示它的结果')}</p>` +
    `<div class="td-figures">${tdFigure(duration, '记录耗时')}${tdFigure(distance, '记录里程', distance === '—' ? '' : '米')}` +
    `${tdFigure(latest?.collected && tdNumber(latest.samples) ? latest.samples : '—', '位置采样点')}${tdFigure(stats.runs, '累计运行', '次')}</div>` +
    `<p class="td-panel-note">${latest ? `${tdEscape(tdTime(latest.at))} · 结果属于当时的版本，未核对与当前场景、配置一致` : '只显示已经保存的结果'}</p></div>`;
}

function tdEdgePanel(facts, stats) {
  const side = (index, en, zh, total, passed, latest, empty) => `<section class="td-side" style="--i:${index}"><span class="td-index">${en}</span><h3>${zh}</h3>` +
    `<div class="td-figures">${tdFigure(total, '运行', '次')}${tdFigure(total ? passed : '—', '完成', total ? '次' : '')}</div>` +
    `<p class="td-record">${latest ? `最近一次：${tdEscape(latest.status.text)} · ${tdEscape(tdTime(latest.at))}` : empty}</p></section>`;
  return `<div class="td-panel td-panel-edge" data-td-panel="edge">` +
    side(0, 'SIMULATION', '仿真里', stats.sim, stats.simPassed, stats.latestSim, '还没有仿真运行记录') +
    side(1, 'ON THE ROBOT', '真机上', stats.real, stats.realPassed, stats.latestReal, '还没有真机执行记录：仿真通过后，在「部署与运行」里安装到机器人') +
    `<p class="td-panel-note">${stats.releases ? `${stats.releases} 次发布记录 · ` : ''}启动真机动作需要单独批准；这里只读记录，不向机器人发任何指令</p></div>`;
}

function tdEvolvePanel(facts, stats) {
  const steps = [['运行记录', stats.runs, '次'], ['位置采样', stats.samples, '点'], ['训练与测试数据', stats.datasets, '份'],
    ['训练 / 仿真作业', stats.jobs, '条'], ['评测与报告', stats.reports, '份']];
  const drawn = steps.some(step => step[1] > 0);
  return `<div class="td-panel td-panel-evolve" data-td-panel="evolve"><ol class="td-loop">` +
    steps.map((step, index) => `<li style="--i:${index}" data-empty="${!(step[1] > 0)}"><b>${step[1] > 0 ? step[1] : '—'}<small>${step[1] > 0 ? step[2] : ''}</small></b><span>${step[0]}</span></li>`).join('') +
    `<li class="td-loop-end" style="--i:${steps.length}"><b>↻</b><span>下一个版本</span></li></ol>` +
    `<p class="td-panel-note">${drawn ? '有数字的环节来自这个任务的保存记录；「—」表示这一环还没有记录' : '流程示意 · 这个任务还没有可回流的记录'}</p></div>`;
}

function tdRail(act) {
  return `<nav class="td-rail" aria-label="展示的六幕">${TD_ACTS.map((item, index) =>
    `<button type="button" data-td-phase="${index}" aria-pressed="${index === act}"><span>${tdTwo(index + 1)}</span>${item.label}<i aria-hidden="true"></i></button>`).join('')}</nav>`;
}

function tdMarkup(st, task, simView, summaries, options = {}) {
  const act = Number.isInteger(options.act) && TD_ACTS[options.act] ? options.act : 0;
  const head = tdHead(st, task, options);
  if (!task) return `${head}<div class="td-display"><div class="td-root"><div class="td-empty"><span class="td-index">TASK DISPLAY</span>` +
    '<h2>从一个任务，看见整个系统</h2><p>还没有可展示的任务。请先在工作台创建任务。</p><a href="#overview">去工作台</a></div></div></div>';
  const facts = tdFacts(st, task, simView, summaries);
  const stats = tdStats(facts, st, task);
  const clip = options.clip && options.clip.state ? options.clip : null;
  const waiting = options.loading && !simView;
  return `${head}<div class="td-display" data-act="${act}" data-cycling="${Boolean(options.cycling)}" data-picture="${tdEscape(clip?.state || 'none')}">` +
    `<div class="td-root"><div class="td-stage"><div data-td-stage></div>${clip?.state === 'ready' ? '' : waiting ? '' : tdPictureNote(clip, facts)}</div>` +
    `<div class="td-shade" aria-hidden="true"></div>${tdBrand(task)}${tdBadge(clip)}` +
    (options.error ? `<div class="td-error" role="alert">${tdEscape(options.error)} · ${simView ? '保留上次读到的数据' : '可以点「刷新」再试'}</div>` : '') +
    (waiting ? '<div class="td-wait" role="status"><span class="td-wait-ring" aria-hidden="true"></span><h2>正在读取任务</h2></div>' : '') +
    `<div class="td-panels">${tdSystemPanel(facts, stats, st, task)}${tdAbilityPanel(facts, stats)}${tdVerifyPanel(facts, stats, clip)}` +
    `${tdEdgePanel(facts, stats)}${tdEvolvePanel(facts, stats)}</div>` +
    `<div class="td-caption"><span class="td-count" data-td-phase-count>${tdTwo(act + 1)} / ${tdTwo(TD_ACTS.length)}</span>` +
    `<h2 data-td-phase-title>${TD_ACTS[act].title}</h2><p data-td-phase-note>${TD_ACTS[act].note}</p></div>` +
    `${tdRail(act)}<footer class="td-foot">${options.updatedAt ? `本机保存的数据 · ${tdEscape(tdTime(options.updatedAt))}` : '本机保存的数据'}</footer></div></div>`;
}
