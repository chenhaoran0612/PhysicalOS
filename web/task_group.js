'use strict';
// Issue #108 — 多机编排: a task arranges several robots on one clock.
//
// The owner's words: 「目前一个任务只能给一台机器进行编排，需要满足给多机编排的能力。例如小黄鸭群舞。」
// Decided with the owner (2026-12-10): a time line with one row per robot; the robots of one task may be of
// different brands and models; this first version arranges and runs from the page of a task.
//
// What this file draws: the section 「多机编排」 at the foot of #task. A person chooses the robots (01, 02 …),
// puts skills of each robot on its row at a second of the clock, and starts the whole plan with one button.
// The rules are kept by brainos/task_group.py and brainos/task_group_plan.py; the page only explains
// beforehand what the server will say.
//
// The section has its own requests (task-group/…) and is drawn again where it stands: the clock of a run
// must not redraw the page (it would close what a person has open).
//
// The functions down to tgSection are pure (data in, facts or markup out): tests/task_group_logic.cjs.
// Loaded after web/task_apps.js (the page of a task) and web/skill_run.js (the confirmations of a run).

const TG_CUE_FORM = 'engine-tgroup-cue';          // forms of the engine* family: the page's own handler shows their errors
const TG_ROBOTS_FORM = 'engine-tgroup-robots';
const TG_START_FORM = 'engine-tgroup-start';
const TG_ALL = 'all';                             // the row choice 「全体机器人」
const TG_FRESH_MS = 15000;                        // the section's data is asked again when the page is drawn after this long
const TG_POLL_MS = 1000, TG_POLL_MISSES = 10;
const TG_WHO_PX = 240, TG_SECOND_PX = 7, TG_MIN_SECONDS = 20;
const TG_STATUS = {pending: '还没到', sent: '已发令', running: '正在做', succeeded: '完成', failed: '失败', skipped: '没有做'};
const TG_RUN_STATE = {running: '正在运行', finished: '运行结束', stopped: '已停止', interrupted: '中断了'};
const TG_LANE_STATE = {out: '已退出', stopped: '已停止'};

// ---------------------------------------------------------------- pure: the plan

const tgLabel = lane => String(lane + 1).padStart(2, '0');
const tgClock = s => { const whole = Math.max(0, Math.floor(Number(s) + 1e-6)); return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}`; };
const tgSeconds = s => `${Math.round(Number(s) * 10) / 10} 秒`;
const tgPlan = view => ({robots: (view.robots || []).map(r => r.id), cues: (view.cues || []).map(c => ({...c}))});
const tgCueName = cue => cue.title || cue.skill_id;
const tgLaneEnd = (cues, lane) => cues.filter(c => c.lane === lane).reduce((end, c) => Math.max(end, c.at_s + c.duration_s), 0);
const tgEnd = cues => cues.reduce((end, c) => Math.max(end, c.at_s + c.duration_s), 0);

// The robots chosen in the picker, as the new line-up: those already in it keep their order, new ones follow.
// The cues of a robot that left go with it; the others follow their robot to its new row.
function tgWithRobots(plan, chosen) {
  const robots = [...plan.robots.filter(id => chosen.includes(id)), ...chosen.filter(id => !plan.robots.includes(id))];
  const cues = plan.cues.filter(c => robots.includes(plan.robots[c.lane])).map(c => ({...c, lane: robots.indexOf(plan.robots[c.lane])}));
  return {robots, cues};
}

// Row `lane` changes places with its neighbour (`by` is -1 or 1); the cues stay with their robots.
function tgMoved(plan, lane, by) {
  const other = lane + by;
  if (other < 0 || other >= plan.robots.length) return plan;
  const robots = [...plan.robots];
  [robots[lane], robots[other]] = [robots[other], robots[lane]];
  return {robots, cues: plan.cues.map(c => ({...c, lane: c.lane === lane ? other : c.lane === other ? lane : c.lane}))};
}

// What a robot can be asked to do: its installed skills that fit it.
const tgSkillsOf = (skills, robotId) => ((skills || {})[robotId]?.items || []).filter(s => s.compatible !== false);

// The skills offered for a row; for 「全体机器人」 every skill some robot has, once.
function tgOffered(view, skills, lane) {
  if (lane !== TG_ALL) return tgSkillsOf(skills, view.robots[lane]?.id);
  const seen = new Map();
  for (const robot of view.robots) for (const skill of tgSkillsOf(skills, robot.id)) if (!seen.has(skill.id)) seen.set(skill.id, skill);
  return [...seen.values()];
}

// The rows a new cue of `skillId` goes to, and the numbers of those that do not have the skill.
function tgTargets(view, skills, lane, skillId) {
  const lanes = lane === TG_ALL ? view.robots.map((_, index) => index) : [lane];
  const have = lanes.filter(index => tgSkillsOf(skills, view.robots[index].id).some(s => s.id === skillId));
  return {lanes: have, without: lanes.filter(index => !have.includes(index)).map(tgLabel)};
}

// The default values a skill declares, as the parameters of a new cue.
function tgDefaults(skill) {
  const out = {};
  for (const decl of skill?.parameters || []) if (decl && decl.name && decl.default !== undefined) out[decl.name] = decl.default;
  return out;
}

const tgNewId = () => 'c' + Math.random().toString(36).slice(2, 10);

// The run whose results the time line shows: the one under way, or the last one when the plan was not changed since.
function tgShownRun(view) {
  const run = view.run;
  if (!run) return null;
  if (run.state === 'running') return run;
  return String(run.started_at || '') >= String(view.updated_at || '') ? run : null;
}

// How long the time line is, in seconds, and where its marks stand.
function tgSpan(view) {
  const run = tgShownRun(view);
  const longest = Math.max(tgEnd(view.cues || []), run ? run.summary?.last_ended_s || 0 : 0, TG_MIN_SECONDS);
  const step = [5, 10, 15, 30, 60, 120, 300, 600, 1800, 3600].find(s => longest / s <= 12) || 3600;
  const total = Math.ceil(longest / step) * step;
  const marks = [];
  for (let at = 0; at <= total; at += step) marks.push(at);
  return {total, marks, step};
}

const tgRealUsed = view => [...new Set((view.cues || []).map(c => c.lane))].map(lane => view.robots[lane]).some(r => r && !r.simulated);

// ---------------------------------------------------------------- pure: markup

function tgRobotNote(robot) {
  if (robot.gone) return '<span class="tg-bad">这台机器人已经删除</span>';
  return `${h(robot.product_label)} · ${robot.simulated ? '仿真' : '真机'} · ${robot.connected ? '已连接' : '<span class="tg-bad">未连接</span>'}`;
}

function tgCueMarkup(cue, total, run) {
  const ran = run ? (run.cues || []).find(c => c.id === cue.id) : null;
  const state = ran ? ran.status : '';
  const tip = `${tgClock(cue.at_s)} ${tgCueName(cue)} · ${tgSeconds(cue.duration_s)}` + (state ? ` · ${TG_STATUS[state] || state}` : '') +
    (ran?.error ? `：${ran.error}` : '');
  return `<button type="button" class="tg-cue${state ? ' is-' + state : ''}" data-action="tgroup-cue" data-id="${h(cue.id)}" ` +
    `style="left:${(cue.at_s / total * 100).toFixed(3)}%;width:${(cue.duration_s / total * 100).toFixed(3)}%" title="${h(tip)}">` +
    `<span>${h(tgCueName(cue))}</span></button>`;
}

function tgLaneMarkup(view, lane, span, run, locked) {
  const robot = view.robots[lane], count = view.robots.length;
  const ranLane = run ? (run.robots || [])[lane] : null;
  const state = ranLane && TG_LANE_STATE[ranLane.state] ? `<span class="tg-lane-state" title="${h(ranLane.reason || '')}">${TG_LANE_STATE[ranLane.state]}</span>` : '';
  const move = locked || count < 2 ? '' :
    `<span class="tg-move">${lane > 0 ? `<button type="button" data-action="tgroup-up" data-id="${lane}" aria-label="${tgLabel(lane)} 号上移">↑</button>` : ''}` +
    `${lane < count - 1 ? `<button type="button" data-action="tgroup-down" data-id="${lane}" aria-label="${tgLabel(lane)} 号下移">↓</button>` : ''}</span>`;
  const cues = (view.cues || []).filter(c => c.lane === lane).map(c => tgCueMarkup(c, span.total, run)).join('');
  return `<div class="tg-lane" data-tg-lane="${lane}" role="listitem"><div class="tg-who"><b>${tgLabel(lane)}</b>` +
    `<div><strong>${h(robot.name || (robot.gone ? '已删除' : robot.id))}</strong><small>${tgRobotNote(robot)}</small></div>${state}${move}</div>` +
    `<div class="tg-track">${cues}</div></div>`;
}

function tgRunLine(view) {
  const run = view.run;
  if (!run) return '';
  const sum = run.summary || {}, done = (sum.succeeded || 0) + (sum.failed || 0) + (sum.skipped || 0);
  const all = done + (sum.pending || 0) + (sum.sent || 0) + (sum.running || 0);
  const lanes = (run.robots || []).filter(r => r.reason && r.state !== 'done')
    .map(r => `<li><b>${h(r.label)} 号</b> ${h(TG_LANE_STATE[r.state] || '')}：${h(r.reason)}${r.stop_error ? `（停止没有确认：${h(r.stop_error)}，请到现场看这台机器人）` : ''}</li>`).join('');
  if (run.state === 'running') {
    const before = run.clock_s < 0 ? `${Math.ceil(-run.clock_s)} 秒后开始` : `${tgClock(run.clock_s)} / ${tgClock(run.duration_s)}`;
    return `<div class="tg-run is-running" role="status"><p><b>正在运行</b> <span data-tg-clock>${before}</span> · 已做完 ${done} / ${all} 个动作</p>${lanes ? `<ul>${lanes}</ul>` : ''}</div>`;
  }
  const stale = tgShownRun(view) ? '' : ' · 之后改过编排';
  const kind = run.state === 'finished' && !(sum.failed || sum.skipped) ? 'is-good' : 'is-warn';
  return `<div class="tg-run ${kind}"><p><b>上次运行：${TG_RUN_STATE[run.state] || h(run.state)}</b> 完成 ${sum.succeeded || 0} · 失败 ${sum.failed || 0} · 没有做 ${sum.skipped || 0}` +
    `${run.stop_reason ? ` · ${h(run.stop_reason)}` : ''}${stale}</p>${lanes ? `<ul>${lanes}</ul>` : ''}` +
    `${run.record_error ? `<p class="tg-bad">${h(run.record_error)}</p>` : ''}</div>`;
}

// The section. `entry` is what is kept for the task: {view, skills, error, loading}.
function tgSection(task, entry) {
  const head = (count, buttons = '') => `<div class="section-head tg-head"><h2>多机编排${count ? ` <span class="badge-count">${count}</span>` : ''}</h2>` +
    `<div class="button-row">${buttons}</div></div>`;
  const open = body => `<section class="tg" id="task-group" aria-label="多机编排" data-tg-task="${h(task.id)}">${body}</section>`;
  const view = entry?.view;
  if (!view) {
    return open(head('') + (entry?.error ? `<div class="tg-empty"><p class="tg-bad">${h(entry.error)}</p>${button('再试一次', 'tgroup-reload', 'small')}</div>`
      : '<div class="tg-empty" aria-busy="true"><p>正在读取…</p></div>'));
  }
  if (!view.robots.length) {
    const any = view.account_robots.length > 0;
    return open(head('') + '<div class="tg-empty"><p>让多台机器人按同一只表做动作，例如群舞。可以是不同品牌型号的机器人。</p>' +
      `<div class="button-row">${any ? button(icon('plus') + ' 选择机器人', 'tgroup-robots') : button('去我的机器人', 'go-robots')}</div></div>`);
  }
  const running = view.run?.state === 'running', span = tgSpan(view), run = tgShownRun(view);
  const buttons = running ? button('全部停止', 'tgroup-stop', 'danger')
    : button('选择机器人', 'tgroup-robots', 'secondary') + button(icon('plus') + ' 添加动作', 'tgroup-add', 'secondary') +
      button('开始运行', 'tgroup-start', '', '', !view.cues.length || view.busy_elsewhere);
  const ruler = span.marks.map(at => `<span style="left:${(at / span.total * 100).toFixed(3)}%">${tgClock(at)}</span>`).join('');
  const now = running && view.run.clock_s >= 0
    ? `<i class="tg-now" data-tg-now style="left:calc(${TG_WHO_PX}px + (100% - ${TG_WHO_PX}px) * ${Math.min(view.run.clock_s / span.total, 1).toFixed(4)})"></i>` : '';
  const lanes = view.robots.map((_, lane) => tgLaneMarkup(view, lane, span, run, running)).join('');
  const hint = view.cues.length ? '' : '<p class="tg-hint">还没有动作。点「添加动作」，给一台或全体机器人排上技能。</p>';
  const busy = view.busy_elsewhere ? '<p class="tg-hint">另一个任务的多机运行正在进行，结束后才能开始这一个。</p>' : '';
  return open(head(`${view.robots.length} 台`, buttons) + tgRunLine(view) + busy +
    `<div class="tg-scroll"><div class="tg-board" style="--tg-who:${TG_WHO_PX}px;--tg-step:${(span.step / span.total * 100).toFixed(3)}%;min-width:${TG_WHO_PX + span.total * TG_SECOND_PX}px" role="list" aria-label="时间轴">` +
    `<div class="tg-ruler" aria-hidden="true"><div></div><div class="tg-marks">${ruler}</div></div>${lanes}${now}</div></div>${hint}`);
}

// ---------------------------------------------------------------- on the page

const tgKept = {};                    // task id -> {view, skills, skillsFor, error, loading, at, timer}

const tgEntry = taskId => (tgKept[taskId] = tgKept[taskId] || {});
const tgTask = () => (typeof project === 'function' ? project() : null);

function tgPaint(taskId) {
  const slot = document.getElementById('task-group'), task = tgTask();
  if (slot && task && task.id === taskId && current === 'task') slot.outerHTML = tgSection(task, tgKept[taskId]);
}

function tgFollow(taskId) {
  const entry = tgEntry(taskId);
  if (entry.timer || entry.view?.run?.state !== 'running') return;
  let misses = 0;
  const end = () => { clearInterval(entry.timer); entry.timer = null; };
  entry.timer = setInterval(async () => {
    try {
      const {run} = await api('task-group/status', {project_id: taskId});
      misses = 0;
      if (!entry.view) return;
      entry.view = {...entry.view, run};
      if (!run || run.state !== 'running') {
        end();
        if (run) toast(run.state === 'finished' ? '多机运行结束' : '多机运行已停止');
      }
      tgPaint(taskId);
    } catch (error) {
      // The next tick asks again; a task that is gone, or a page that was signed out, stops asking.
      misses += 1;
      if (misses >= TG_POLL_MISSES || !(state.projects || []).some(p => p.id === taskId)) { end(); entry.at = 0; }
    }
  }, TG_POLL_MS);
}

function tgSkillsRead(taskId) {
  const entry = tgEntry(taskId), key = (entry.view?.robots || []).map(r => `${r.id}:${r.connected}`).join('|');
  if (!key || entry.skillsFor === key) return entry.skillsAsked;
  entry.skillsFor = key;
  entry.skillsAsked = api('task-group/skills', {project_id: taskId})
    .then(answer => { if (entry.skillsFor === key) entry.skills = answer.skills || {}; },     // not an answer for an earlier line-up
          () => { if (entry.skillsFor === key) entry.skillsFor = ''; });
  return entry.skillsAsked;
}

function tgTake(taskId, view) {
  const entry = tgEntry(taskId);
  Object.assign(entry, {view, error: '', loading: false, at: Date.now()});
  tgSkillsRead(taskId);
  tgFollow(taskId);
  tgPaint(taskId);
}

function tgLoad(taskId, force = false) {
  const entry = tgEntry(taskId);
  if (entry.loading || (!force && entry.at && Date.now() - entry.at < TG_FRESH_MS)) return;
  entry.loading = true;
  api('task-group/view', {project_id: taskId}).then(view => tgTake(taskId, view), error => {
    Object.assign(entry, {error: error?.message || '读取多机编排失败', loading: false, at: Date.now()});
    tgPaint(taskId);
  });
}

async function tgSave(taskId, plan) {
  tgTake(taskId, await api('task-group/save', {project_id: taskId, robots: plan.robots, cues: plan.cues}));
}

// ---------------------------------------------------------------- dialogs

function tgRobotsDialog(task, view) {
  const chosen = view.robots.map(r => r.id);
  const rowsHtml = [...view.robots.filter(r => !r.gone), ...view.account_robots.filter(r => !chosen.includes(r.id))].map(robot =>
    `<label class="tg-pick"><input type="checkbox" name="robot" value="${h(robot.id)}" ${chosen.includes(robot.id) ? 'checked' : ''}>` +
    `<span><strong>${h(robot.name || robot.id)}</strong><small>${tgRobotNote(robot)}</small></span></label>`).join('');
  const note = view.cues.length ? '<p class="subtitle">取消勾选一台机器人，排给它的动作会一起删掉。</p>' : '';
  form('选择参加的机器人', `${h(task.name)} · 可以是不同品牌型号`, `<div class="tg-picks">${rowsHtml}</div>${note}`, TG_ROBOTS_FORM, '保存', `data-id="${h(task.id)}"`);
}

function tgSkillOptions(view, skills, lane, chosen = '') {
  const offered = tgOffered(view, skills, lane);
  return offered.map(s => `<option value="${h(s.id)}" ${s.id === chosen ? 'selected' : ''}>${h(s.title || s.id)}</option>`).join('');
}

function tgSkillNote(view, skills, lane) {
  if (tgOffered(view, skills, lane).length) return '';
  if (lane === TG_ALL) return '还没有读到任何一台机器人的技能：先连接它们。';
  const robot = view.robots[lane];
  return (skills || {})[robot.id]?.error || '这台机器人上没有可以运行的技能。';
}

function tgCueFields(view, skills, cue, lane) {
  const editing = Boolean(cue.id);
  const laneField = editing
    ? `<input type="hidden" name="lane" value="${cue.lane}">${field('机器人', `<input value="${h(tgLabel(cue.lane) + ' ' + (view.robots[cue.lane]?.name || ''))}" disabled>`)}`
    : field('机器人', `<select name="lane" data-tg-lane-choice>${view.robots.length > 1 ? `<option value="${TG_ALL}" ${lane === TG_ALL ? 'selected' : ''}>全体机器人（一起做）</option>` : ''}` +
      view.robots.map((robot, index) => `<option value="${index}" ${lane === index ? 'selected' : ''}>${tgLabel(index)} ${h(robot.name || '')}</option>`).join('') + '</select>');
  const known = tgOffered(view, skills, lane).some(s => s.id === cue.skill_id);
  const kept = editing && !known ? `<option value="${h(cue.skill_id)}" selected>${h(tgCueName(cue))}</option>` : '';
  return laneField +
    field('技能', `<select name="skill_id" data-tg-skill-choice required>${kept}${tgSkillOptions(view, skills, lane, cue.skill_id)}</select>`,
          `<span data-tg-skill-note>${h(tgSkillNote(view, skills, lane))}</span>`) +
    `<div class="tg-two">${field('开始时间（秒）', `<input name="at_s" type="number" min="0" step="0.1" value="${cue.at_s}" required>`, '从按下开始算起')}` +
    `${field('预计用时（秒）', `<input name="duration_s" type="number" min="0.1" step="0.1" value="${cue.duration_s}" required>`, '这段时间里这台机器人不排别的动作')}</div>` +
    `<details class="tg-params"><summary>参数（一般不用改）</summary><textarea name="parameters" rows="4" spellcheck="false">${h(JSON.stringify(cue.parameters || {}, null, 2))}</textarea></details>` +
    (editing ? `<div class="button-row tg-remove">${button('删除这个动作', 'tgroup-cue-remove', 'danger small', cue.id)}</div>` : '');
}

function tgCueDialog(task, entry, cue, lane) {
  const view = entry.view, editing = Boolean(cue.id);
  form(editing ? '修改动作' : '添加动作', h(task.name), tgCueFields(view, entry.skills, cue, lane), TG_CUE_FORM, editing ? '保存' : '添加',
       `data-id="${h(task.id)}" data-cue="${h(cue.id || '')}"`);
}

function tgStartDialog(task, view) {
  const lanes = new Set(view.cues.map(c => c.lane)).size, real = tgRealUsed(view);
  const facts = `<p class="tg-start-facts">${lanes} 台机器人 · ${view.cues.length} 个动作 · 共 ${tgClock(view.duration_s)}。按下后倒数 3 秒开始。</p>`;
  const confirm = real
    ? notice('<b>真机</b> 编排里有真实的机器人，开始后它们会真的运动。运行中随时可以按「全部停止」；软件停止不能替代硬件急停。', true) +
      skillRunTick('onsite_confirmed', '现场有人看着每一台机器人，场地里没有人和障碍物，急停按钮够得着。') +
      skillRunTick('hardware_authorized', '我授权这些机器人按这份编排运动。')
    : `<input type="hidden" name="hardware_authorized" value="${SKILL_RUN_SIM_GO}">`;
  form('开始多机运行', h(task.name), facts + confirm, TG_START_FORM, real ? '授权并开始' : '开始', `data-id="${h(task.id)}"`);
}

// The skill choices follow the chosen row; the parameters follow the chosen skill.
function tgDialogChanged(event) {
  const formEl = event.target.closest(`form[data-form="${TG_CUE_FORM}"]`);
  if (!formEl) return;
  const entry = tgKept[formEl.dataset.id], view = entry?.view;
  if (!view) return;
  const raw = formEl.elements.lane.value, lane = raw === TG_ALL ? TG_ALL : Number(raw);
  if (event.target.matches('[data-tg-lane-choice]')) {
    formEl.elements.skill_id.innerHTML = tgSkillOptions(view, entry.skills, lane);
    formEl.querySelector('[data-tg-skill-note]').textContent = tgSkillNote(view, entry.skills, lane);
    formEl.elements.at_s.value = Math.round((lane === TG_ALL ? tgEnd(view.cues) : tgLaneEnd(view.cues, lane)) * 10) / 10;
  }
  if (event.target.matches('[data-tg-lane-choice],[data-tg-skill-choice]')) {
    const skill = tgOffered(view, entry.skills, lane).find(s => s.id === formEl.elements.skill_id.value);
    formEl.elements.parameters.value = JSON.stringify(tgDefaults(skill), null, 2);
  }
}

// ---------------------------------------------------------------- what the buttons and forms do

async function tgAction(type, id) {
  const task = tgTask();
  if (!task) return toast('这个任务已经不在了');
  const entry = tgEntry(task.id), view = entry.view;
  if (type === 'tgroup-reload') return tgLoad(task.id, true);
  if (!view) return undefined;
  if (type === 'tgroup-robots') return tgRobotsDialog(task, view);
  if (type === 'tgroup-up' || type === 'tgroup-down') return tgSave(task.id, tgMoved(tgPlan(view), Number(id), type === 'tgroup-up' ? -1 : 1)).catch(error => toast(error.message));
  if (type === 'tgroup-add') {
    await tgSkillsRead(task.id);
    const lane = view.robots.length > 1 ? TG_ALL : 0;
    const first = tgOffered(view, entry.skills, lane)[0];
    return tgCueDialog(task, entry, {lane, at_s: Math.round(tgEnd(view.cues) * 10) / 10, duration_s: view.limits.default_duration_s,
                                    skill_id: first?.id || '', parameters: tgDefaults(first)}, lane);
  }
  if (type === 'tgroup-cue') {
    const cue = view.cues.find(c => c.id === id);
    if (!cue) return undefined;
    if (view.run?.state === 'running') return toast('运行中不能修改动作');
    await tgSkillsRead(task.id);
    return tgCueDialog(task, entry, cue, cue.lane);
  }
  if (type === 'tgroup-cue-remove') {
    const plan = tgPlan(view);
    await tgSave(task.id, {...plan, cues: plan.cues.filter(c => c.id !== id)});
    $('#dialog').close();
    return toast('已删除这个动作');
  }
  if (type === 'tgroup-start') return tgStartDialog(task, view);
  if (type === 'tgroup-stop') {
    const {run} = await api('task-group/stop', {project_id: task.id});
    entry.view = {...entry.view, run};
    tgPaint(task.id);
    return toast('已让全部机器人停止');
  }
  return undefined;
}

async function tgSubmit(kind, p, f) {
  const taskId = f.dataset.id, entry = tgEntry(taskId), view = entry.view;
  if (!view) throw Error('多机编排还没有读出来，请稍后再试');
  if (kind === TG_ROBOTS_FORM) {
    const chosen = [...f.querySelectorAll('input[name="robot"]:checked')].map(box => box.value);
    await tgSave(taskId, tgWithRobots(tgPlan(view), chosen));
    $('#dialog').close();
    return toast(chosen.length ? `已选择 ${chosen.length} 台机器人` : '已清空阵容');
  }
  if (kind === TG_CUE_FORM) {
    const lane = p.lane === TG_ALL ? TG_ALL : Number(p.lane), plan = tgPlan(view);
    if (!p.skill_id) throw Error('请选择技能');
    const skill = tgOffered(view, entry.skills, lane).find(s => s.id === p.skill_id);
    const old = plan.cues.find(c => c.id === f.dataset.cue);
    const made = {skill_id: p.skill_id, title: skill?.title || (old && old.skill_id === p.skill_id ? old.title : '') || '',
                  at_s: Number(p.at_s), duration_s: Number(p.duration_s), parameters: parse(p.parameters || '{}')};
    let without = [];
    if (old) Object.assign(old, made);
    else {
      const targets = tgTargets(view, entry.skills, lane, p.skill_id);
      if (!targets.lanes.length) throw Error('所选的机器人上没有这个技能');
      without = targets.without;
      for (const index of targets.lanes) plan.cues.push({...made, id: tgNewId(), lane: index});
    }
    await tgSave(taskId, plan);
    $('#dialog').close();
    return toast(without.length ? `已添加；${without.join('、')} 号没有这个技能，没有排上` : old ? '已保存' : '已添加');
  }
  if (kind === TG_START_FORM) {
    const {run} = await api('task-group/start', {project_id: taskId, ...skillRunConfirmations(f)});
    entry.view = {...entry.view, run};
    $('#dialog').close();
    tgFollow(taskId);
    tgPaint(taskId);
    return toast('多机运行已开始');
  }
  return undefined;
}

// Called while the page of a task is drawn: the section as it is known now; what is missing is asked for.
function taskGroupSection() {
  const task = tgTask();
  if (!task) return '';
  tgLoad(task.id);
  return tgSection(task, tgKept[task.id]);
}

function tgInstall() {
  const baseAction = action, baseSubmit = engineSubmit, baseTask = views.task;
  action = async (type, id, el) => (String(type).startsWith('tgroup-') ? tgAction(type, id, el) : baseAction(type, id, el));
  engineSubmit = async (kind, p, f) => (String(kind).startsWith('engine-tgroup-') ? tgSubmit(kind, p, f) : baseSubmit(kind, p, f));
  document.addEventListener('change', tgDialogChanged);
  if (!baseTask) return;
  // The page of one task (it starts with the way back to all tasks): the section comes last.
  views.task = function () {
    const html = baseTask();
    return tgTask() && html.startsWith('<div class="tw-back">') ? html + taskGroupSection() : html;
  };
}

if (typeof document !== 'undefined') document.addEventListener('DOMContentLoaded', tgInstall);
if (typeof module !== 'undefined') module.exports = {tgLabel, tgClock, tgWithRobots, tgMoved, tgOffered, tgTargets, tgDefaults, tgShownRun, tgSpan, tgRealUsed, tgSection, tgLaneEnd, tgEnd};
