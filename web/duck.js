'use strict';
// Issue #63: the Microduck AD-P102's skill models and their training, on 「训练与改进」.
//
// What there is comes with the state (`state.duck_kit`, brainos/duck_kit.py): the skill models, which of
// them this installation has a package of, and whether a simulated duck can be added. What changes while
// one watches (a show's phase, the picture, the training figures) is asked for by this file and drawn in
// place: the block is one element that is kept and put back after every redraw of the page, so a playing
// video or a running show is not thrown away when the rest of the page is drawn again.

const DUCK_ROUTE = 'training';
const DUCK_STATUS_MS = 300;
const DUCK_IDLE_MS = 2000;
const DUCK_TRAINING_MS = 15000;
const DUCK_ENDED = ['succeeded', 'failed', 'stopped', 'error'];
const DUCK_REASONS = {
  complete: '完整演完', completed: '完整演完', timeout: '超时，没有按要求收尾', time_limit: '超时，没有按要求收尾',
  stopped: '已停止', replaced: '被新的一次运行替换', simulation_error: '仿真出错，已复位',
  nonfoot_ground_contact: '脚以外的部位触地', beak_ground_contact: '喙触地',
  nonright_contact_before_scored_kick: '射门前球被别的部位碰到',
};

// ---------------------------------------------------------------- pure
const duckEsc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));

// Issue #101: more than one duck has skill models (`state.duck_kits`); the block shows one at a time.
function duckKits() {
  const all = typeof state === 'object' && state && Array.isArray(state.duck_kits) ? state.duck_kits : [];
  const found = all.filter(k => k && Array.isArray(k.shows) && k.shows.length);
  return found.length ? found : (typeof state === 'object' && state && state.duck_kit ? [state.duck_kit] : []);
}
function duckChosen(kits, wanted) {
  return kits.find(k => k.profile_id === wanted) || kits[0] || {};
}
// The other duck is named in a request for a video; the Microduck's addresses are as they always were.
function duckKitQuery() {
  const first = typeof state === 'object' && state && state.duck_kit ? state.duck_kit.profile_id : '';
  const chosen = duckKit().profile_id || '';
  return chosen && chosen !== first ? `&kit=${encodeURIComponent(chosen)}` : '';
}
function duckKit(source) {
  const raw = source || duckChosen(duckKits(), typeof duckState === 'object' ? duckState.kit : '');
  return {...raw, shows: Array.isArray(raw.shows) ? raw.shows : [], available: raw.available === true,
    problem: String(raw.problem || ''), engine: raw.engine || {}};
}
const duckScore = pair => Array.isArray(pair) && pair.length === 2 ? `${pair[0]}/${pair[1]}` : '—';
const duckSteps = n => typeof n === 'number' ? n.toLocaleString('en-US') : '—';
function duckOrigin(origin) {
  if (!origin) return '';
  const steps = typeof origin.steps === 'number' ? ` · ${duckSteps(origin.steps)} 步` : '';        // issue #101: a model whose records give no step count
  return `第 ${origin.round} 轮第 ${origin.update} 次更新${steps} · ${origin.device}`;
}
// The simulated ducks among the robots of the state (the state names a simulated robot's body, not its profile).
const DUCK_ADAPTER = 'brainos.duck_body:body';
const duckRobots = (robots, adapter) => (Array.isArray(robots) ? robots : []).filter(r => r && r.sim && r.sim.adapter === (adapter || DUCK_ADAPTER));
const duckReason = reason => DUCK_REASONS[reason] || String(reason || '');

// What the stage says about a run. `asked`: the run this page asked for and has not seen answered yet.
function duckRunLine(status, asked, shows) {
  const title = id => (shows.find(s => s.id === id) || {}).title || id;
  if (!status) return {text: '还没有连接到这个仿真小鸭', tone: ''};
  if (status.error && (status.state === 'error' || !status.run_id)) return {text: status.error, tone: 'bad'};
  if (asked && status.run_id !== asked.run_id) return {text: `正在准备「${title(asked.show)}」…`, tone: 'busy'};
  if (!status.run_id || status.state === 'idle') return {text: status.running ? '站在起点，可以开始' : '这个仿真小鸭没有在运行', tone: ''};
  const name = `「${title(status.show)}」`;
  if (status.state === 'starting') return {text: `正在准备${name}…`, tone: 'busy'};
  if (status.state === 'running') return {text: `${name}${status.phase ? ' · ' + status.phase : ''}`, tone: 'busy'};
  const result = status.result || {};
  const took = typeof result.duration_s === 'number' ? `，用时 ${result.duration_s.toFixed(2)} 秒` : '';
  if (status.state === 'succeeded') return {text: `${name}完整演完${took}`, tone: 'good'};
  if (status.state === 'stopped') return {text: `${name}已停止`, tone: ''};
  return {text: `${name}没有成功：${duckReason(result.reason) || status.error || '原因没有记录'}${took}`, tone: 'bad'};
}

// The evaluations of one show as the points of a line: x by order, y by passes out of the episodes.
function duckSpark(series, width, height) {
  const rows = (Array.isArray(series) ? series : []).filter(r => Array.isArray(r) && typeof r[2] === 'number' && r[3] > 0);
  if (!rows.length) return '';
  const step = rows.length > 1 ? (width - 4) / (rows.length - 1) : 0;
  return rows.map((r, i) => `${(2 + i * step).toFixed(1)},${(height - 2 - (height - 4) * Math.min(1, r[2] / r[3])).toFixed(1)}`).join(' ');
}
function duckFigure(figure) {
  if (!figure || typeof figure.successes !== 'number') return {score: '—', where: ''};
  return {score: `${Number(figure.successes)}/${Number(figure.episodes)}`, where: `第 ${figure.round} 轮第 ${figure.update} 次${figure.device ? ' · ' + figure.device : ''}`};
}
function duckAgo(seconds, now) {
  if (typeof seconds !== 'number') return '';
  const d = Math.max(0, now - seconds);
  return d < 90 ? '刚刚' : d < 3600 ? `${Math.round(d / 60)} 分钟前` : d < 86400 ? `${Math.round(d / 3600)} 小时前` : `${Math.round(d / 86400)} 天前`;
}
function duckTrainingSource(training, now) {
  if (!training || training.source === 'none') return training && training.checking ? '正在询问本机的训练看板…' : '这个安装里没有训练记录，本机的训练看板也没有应答';
  const when = duckAgo(training.last_update || training.generated_at, now);
  if (training.trained_on && training.source === 'snapshot') return `安装包里的记录${training.trained_on ? '，' + training.trained_on : ''}`;      // issue #101: trained elsewhere, nothing to ask on this computer
  if (training.source === 'live') return `来自本机的训练看板${when ? '，训练文件最后变更于' + when : ''}`;
  return `安装包里的记录${when ? '，训练文件最后变更于' + when : ''}；本机的训练看板没有应答`;
}

// ---------------------------------------------------------------- drawing
const duckState = {kit: '', root: null, robot: '', status: null, asked: null, replay: '', replayLabel: '', training: null, timer: 0, trainingTimer: 0,
  drawn: {}, busy: false, frame: 0, evidence: null, set: null, setting: false};

// Issue #67: a model with a package is a skill of the robot. `bound`: what the chosen simulated duck says
// about it (`{installed, error}`), nothing when no duck is chosen or it has not answered yet.
function duckSkillLine(show, bound) {
  const skill = show.skill;
  if (!skill || !skill.id) return '';
  const where = !bound ? '添加仿真小鸭时自动装上'
    : bound.installed ? (bound.error || '已装在这个仿真小鸭上')
      : `没有装到这个仿真小鸭上${bound.error ? '：' + bound.error : ''}`;
  return `<p class="duck-skill" data-tone="${bound ? (bound.installed && !bound.error ? 'good' : 'bad') : ''}"><span class="duck-skill-tag">技能</span>`
    + `<code>${duckEsc(skill.id)}</code><span>v${duckEsc(skill.version)}</span><span>${duckEsc(where)}</span></p>`;
}

function duckShowRow(show, canRun, performing, bound, open) {
  const a = show.acceptance || {};
  const chip = `<span class="duck-chip duck-${duckEsc(show.status)}">${duckEsc(show.status_name)}</span>`;
  const scores = show.acceptance ? `<span class="duck-score"><b>${duckScore(a.fixed)}</b> 固定组</span><span class="duck-score"><b>${duckScore(a.independent)}</b> 独立组</span>` : '';
  const timed = show.seconds ? `<span>每段 ${duckEsc(duckSeconds(show.seconds))}</span>` : '';
  const records = show.packaged || (show.history || []).length || show.curves
    ? `<button type="button" class="button small secondary" data-duck-evidence="${duckEsc(show.id)}" aria-expanded="${open ? 'true' : 'false'}">训练与验收</button>` : '';
  const buttons = (show.packaged
    ? `<button type="button" class="button small" data-duck-run="${duckEsc(show.id)}" ${canRun && !performing ? '' : 'disabled'}>运行</button>`
      + `<button type="button" class="button small secondary" data-duck-replay="${duckEsc(show.id)}">验收录像</button>`
    : '') + records;
  return `<li class="duck-show" data-duck-show="${duckEsc(show.id)}"><div class="duck-show-main"><h3>${duckEsc(show.title)} ${chip}</h3>`
    + `<p>${duckEsc(show.summary)}</p><div class="duck-show-facts">${scores}${timed}<span>${duckEsc(duckOrigin(show.origin))}</span></div>`
    + duckSkillLine(show, bound)
    + (show.note ? `<p class="duck-note">${duckEsc(show.note)}</p>` : '')
    + (!['training', 'archived'].includes(show.status) && !show.packaged ? '<p class="duck-note">这个安装里没有它的模型包。</p>' : '')
    + `</div><div class="duck-show-actions">${buttons}</div></li>`;
}

function duckTabs(kits, chosen) {
  if (kits.length < 2) return '';
  return `<div class="duck-tabs" role="tablist" aria-label="有技能模型的机器人">${kits.map(k => `<button type="button" role="tab" class="duck-tab" `
    + `aria-selected="${k.profile_id === chosen ? 'true' : 'false'}" data-duck-kit="${duckEsc(k.profile_id)}">${duckEsc(k.vendor)} · ${duckEsc(k.model)}`
    + `<span>${k.shows.filter(s => s.packaged).length}</span></button>`).join('')}</div>`;
}

function duckHead(kit) {
  const count = kit.shows.filter(s => s.packaged).length;
  return duckTabs(duckKits(), kit.profile_id)
    + `<header class="duck-head"><img src="/robot_images/${duckEsc(kit.profile_id || 'microduck-adp102')}.webp" alt="" width="84" height="84">`
    + `<div><span class="duck-eyebrow">技能模型</span><h2>${duckEsc(kit.vendor || 'Microduck')} · ${duckEsc(kit.model || 'AD-P102')}</h2>`
    + `<p>${count} 个模型包 · 在 MuJoCo ${duckEsc(kit.engine.mujoco || '')} 上验收和运行 · 仿真结果，不是现场证据</p>`
    + `<p class="duck-head-skills">仿真里训练出的每个模型都是这个品牌型号的技能：仿真小鸭自带，在「我的机器人」里可以运行，也可以编排进机器人应用。</p></div></header>`;
}

function duckStage(kit, ducks) {
  const options = ducks.map(r => `<option value="${duckEsc(r.id)}" ${r.id === duckState.robot ? 'selected' : ''}>${duckEsc(r.name)}</option>`).join('');
  const pick = ducks.length > 1 ? `<select class="duck-pick" aria-label="仿真小鸭">${options}</select>` : '';
  const empty = !ducks.length
    ? `<div class="duck-empty"><b>还没有仿真小鸭</b>${kit.available ? '添加一个，技能模型就在它身上运行。' : duckEsc(kit.problem)}`
      + (kit.available ? '<div><button type="button" class="button" data-duck-add>添加仿真小鸭</button></div>' : '') + '</div>'
    : '';
  return `<div class="duck-stage"><div class="duck-screen">${empty}<img class="duck-frame" alt="仿真小鸭的实时画面" draggable="false" hidden>`
    + `<video class="duck-video" controls playsinline hidden></video></div>`
    + `<div class="duck-bar"><div class="duck-progress" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0"><i></i></div>`
    + `<p class="duck-line" role="status"></p><div class="duck-bar-actions">${pick}`
    + `<button type="button" class="button small secondary" data-duck-live hidden>回到实时画面</button>`
    + `<button type="button" class="button small danger" data-duck-stop hidden>停止</button>`
    + `<button type="button" class="button small secondary" data-duck-home hidden>回到起点</button></div></div></div>`;
}

function duckTrainingBlock(training, now) {
  const tasks = training && Array.isArray(training.tasks) ? training.tasks : [];
  const rows = tasks.map(t => {
    const best = duckFigure(t.best), latest = duckFigure(t.latest), points = duckSpark(t.series, 160, 36), release = duckRelease(t.release);
    return `<tr><td><span class="cell-main">${duckEsc(t.title)}</span><span class="cell-sub">${duckEsc(t.id)}${t.active ? '' : ' · 历史版本'}</span></td>`
      + `<td><b class="duck-big">${duckEsc(release.score)}</b><span class="cell-sub">${duckEsc(release.where)}</span></td>`
      + `<td>${t.run_count ? `<b class="duck-big">${Number(t.run_count)} 轮</b><span class="cell-sub">${duckEsc(duckSteps(t.run_steps))} 步</span>` : '—'}</td>`
      + `<td><b class="duck-big">${duckEsc(best.score)}</b><span class="cell-sub">${duckEsc(best.where)}</span></td>`
      + `<td><b class="duck-big">${duckEsc(latest.score)}</b><span class="cell-sub">${duckEsc(latest.where)}</span></td>`
      + `<td>${Number(t.evaluations) || 0} 次</td><td>${points ? `<svg class="duck-spark" viewBox="0 0 160 36" role="img" aria-label="${duckEsc(t.title)}历次评估的通过数"><polyline points="${points}"/></svg>` : '—'}</td></tr>`;
  }).join('');
  const link = training && training.dashboard
    ? `<a class="button small secondary" href="${duckEsc(training.dashboard)}/" target="_blank" rel="noopener noreferrer">打开完整训练看板</a>` : '';
  return `<div class="duck-training-head"><div><h3>训练进展</h3><p>${duckEsc(duckTrainingSource(training, now))}`
    + `${training && training.rounds ? ` · 共 ${training.rounds} 轮` : ''} · 每次评估是固定十个起姿的整段通过数</p></div>${link}</div>`
    + (rows ? `<div class="table-wrap"><table class="duck-table"><thead><tr><th>节目</th><th>交付的版本</th><th>训练</th><th>历史最佳</th><th>最新评估</th><th>评估</th><th>走势</th></tr></thead><tbody>${rows}</tbody></table></div>` : '');
}

// ---------------------------------------------------------------- issue #79: how one model was trained and accepted
const DUCK_CONFIG = [['num_envs', '并行环境'], ['horizon', '每次采样步数'], ['epochs', '每批数据训练轮数'], ['minibatch', '小批量'],
  ['hidden', '隐藏层宽度'], ['learning_rate', '学习率'], ['initial_action_std', '初始动作噪声'], ['gamma', '折扣 γ'], ['lam', 'GAE λ'],
  ['clip', '裁剪范围'], ['entropy', '熵系数'], ['seed', '训练随机种子']];
const DUCK_RUN_STATES = {completed: '完成', running: '进行中', failed: '失败', startup_failed: '没有启动', stopped: '停止'};
const DUCK_RUNS_SHOWN = 8;
function duckSeconds(pair) {
  if (!Array.isArray(pair) || pair.length !== 2 || typeof pair[0] !== 'number' || typeof pair[1] !== 'number') return '';
  return pair[0] === pair[1] ? `${pair[0].toFixed(2)} 秒` : `${pair[0].toFixed(2)}–${pair[1].toFixed(2)} 秒`;
}
function duckRelease(release) {
  if (!release || typeof release.round !== 'number') return {score: '—', where: ''};
  const seconds = duckSeconds(release.seconds);
  return {score: `${duckScore(release.fixed)} · ${duckScore(release.independent)}`,
    where: `第 ${release.round} 轮第 ${release.update} 次${seconds ? ' · ' + seconds : ''}${release.device ? ' · ' + release.device : ''}`};
}
function duckVersionName(v) { return `第 ${v.round} 轮第 ${v.update} 次更新`; }

function duckCaseRows(show, group) {
  return group.cases.map(c => `<tr><td class="duck-mono">${duckEsc(c.seed)}</td><td>${c.success ? '<span class="duck-pass">通过</span>' : `<span class="duck-fail">没有通过${c.reason ? '：' + duckEsc(duckReason(c.reason)) : ''}</span>`}</td>`
    + `<td>${c.steps === null || c.steps === undefined ? '' : duckEsc(duckSteps(c.steps))}</td><td>${typeof c.duration_s === 'number' ? duckEsc(c.duration_s.toFixed(2)) + ' 秒' : ''}</td>`
    + `<td>${c.recording ? `<button type="button" class="button small secondary" data-duck-recording="${duckEsc(show)}|${duckEsc(group.id)}|${duckEsc(c.seed)}">播放</button>` : ''}</td></tr>`).join('');
}

function duckAcceptance(evidence) {
  const r = evidence.records;
  if (!r) return `<p class="duck-ev-none">${duckEsc(evidence.problem || '这个安装里没有它的模型包，也就没有逐场的验收记录。')}</p>`;
  const p = r.protocol || {};
  const span = typeof p.min_s === 'number' ? `，从起点开始到完整收尾用时在 ${p.min_s}–${p.max_s} 秒之间` : '';
  const groups = r.groups.filter(g => g.id !== 'zero' && !g.extra);
  // Issue #101: the same seeds under other conditions (control delay, supply voltage, floor friction): one line per condition.
  const extra = r.groups.filter(g => g.extra);
  const sweep = extra.length ? `<div class="duck-ev-group"><h5>条件扫描 <b>${duckScore([extra.reduce((n, g) => n + g.passed, 0), extra.reduce((n, g) => n + g.total, 0)])}</b>`
    + `<span>同样的起姿，换控制延迟、供电电压和地面摩擦各跑一遍</span></h5><div class="table-wrap"><table class="duck-table duck-cases"><thead><tr><th>条件</th><th>通过</th><th>用时</th></tr></thead><tbody>`
    + extra.map(g => `<tr><td>${duckEsc(g.name)}</td><td>${g.passed === g.total ? '<span class="duck-pass">' : '<span class="duck-fail">'}${duckScore([g.passed, g.total])}</span></td>`
      + `<td>${duckEsc(duckSeconds([g.min_s, g.max_s]))}</td></tr>`).join('') + '</tbody></table></div></div>' : '';
  const facts = (r.facts || []).length ? `<dl class="duck-ev-facts">${r.facts.map(([name, value]) => `<div><dt>${duckEsc(name)}</dt><dd>${duckEsc(value)}</dd></div>`).join('')}</dl>` : '';
  const real = (r.real_robot || []).length ? `<div class="duck-ev-group"><h5>真机上跑过</h5><ul class="duck-ev-real">${r.real_robot.map(line => `<li>${duckEsc(line)}</li>`).join('')}</ul></div>` : '';
  const zero = r.groups.find(g => g.id === 'zero'), independent = r.groups.find(g => g.id === 'independent');
  const control = zero && independent
    ? `<p class="duck-ev-control"><b>${duckScore([zero.passed, zero.total])}</b> 对照：独立组同样的十个起姿，只按编舞、不加训练出的修正。${zero.passed < zero.total ? `训练出的修正让它从 ${zero.passed} 个提高到 ${independent.passed} 个。` : '只按编舞也能通过，训练出的修正没有让它变差。'}</p>` : '';
  return `<p class="duck-ev-rule">每个起姿都要完整演完${duckEsc(span)}；固定组和独立组各十个起姿全部通过才算交付。仿真结果，不是现场证据。</p>`
    + groups.map(g => `<div class="duck-ev-group"><h5>${duckEsc(g.name)} <b>${duckScore([g.passed, g.total])}</b><span>${duckEsc(duckSeconds([g.min_s, g.max_s]))}</span></h5>`
      + `<div class="table-wrap"><table class="duck-table duck-cases"><thead><tr><th>起姿</th><th>结果</th><th>控制步数</th><th>用时</th><th>录像</th></tr></thead><tbody>${duckCaseRows(evidence.show, g)}</tbody></table></div></div>`).join('')
    + sweep + facts + real + control;
}

function duckTraining(evidence, task) {
  const t = (evidence.records && evidence.records.training) || null;
  const current = (evidence.versions || []).find(v => v.current);
  const facts = t ? [
    ['这一版', current ? duckVersionName(current) : ''], ['累计训练步数', duckSteps(t.steps)],
    ['更新次数', t.updates !== null ? `${t.updates}${t.requested_updates ? ' / 最多 ' + t.requested_updates : ''}` : ''],
    ['为什么停下', t.stop_reason], ['训练设备', t.device], ['软件', [t.torch && 'PyTorch ' + t.torch, t.mujoco && 'MuJoCo ' + t.mujoco].filter(Boolean).join(' · ')],
    ...DUCK_CONFIG.filter(([key]) => t.config && t.config[key] !== undefined).map(([key, name]) => [name, String(t.config[key])]),
  ].filter(([, value]) => value) : [];
  const runs = task && Array.isArray(task.runs) ? task.runs : [];
  const recent = runs.slice(-DUCK_RUNS_SHOWN).reverse().map(run => `<tr><td>第 ${duckEsc(run.round)} 轮</td><td>${duckEsc(Object.hasOwn(DUCK_RUN_STATES, run.state) ? DUCK_RUN_STATES[run.state] : run.state)}</td>`
    + `<td>${run.updates === null ? '' : duckEsc(run.updates) + ' 次'}</td><td>${duckEsc(duckSteps(run.steps))}</td><td>${duckEsc(run.device)}</td></tr>`).join('');
  return (facts.length ? `<dl class="duck-ev-facts">${facts.map(([name, value]) => `<div><dt>${duckEsc(name)}</dt><dd>${duckEsc(value)}</dd></div>`).join('')}</dl>` : '<p class="duck-ev-none">这个安装里没有这一版的训练记录。</p>')
    + (t && t.method ? `<p class="duck-ev-method">${duckEsc(t.method)}</p>` : '')
    + (task ? `<p class="duck-ev-sum">这个节目一共训练了 <b>${Number(task.run_count) || 0}</b> 轮，累计 <b>${duckEsc(duckSteps(task.run_steps))}</b> 步，评估 <b>${Number(task.evaluations) || 0}</b> 次。</p>`
      + (recent ? `<div class="table-wrap"><table class="duck-table duck-runs"><thead><tr><th>最近的训练</th><th>结果</th><th>更新</th><th>步数</th><th>设备</th></tr></thead><tbody>${recent}</tbody></table></div>` : '')
      : '<p class="duck-ev-none">本机的训练看板没有应答，这个安装也没有带上训练进展，所以这里没有历次训练。</p>');
}

// ---------------------------------------------------------------- issue #101: the curves of every training run
const DUCK_CURVE = {width: 560, height: 150, left: 46, right: 8, top: 10, bottom: 22};
const DUCK_CURVE_PARTS = [[1, '平均回报', '每一回合的奖励总和，在并行的机器人上取平均'], [2, '平均回合长度（步）', '一回合走了多少步才结束；越接近整段动作的长度，中途摔倒越少']];
function duckCurveNumber(value) {
  const size = Math.abs(value);
  if (!size) return '0';
  return size >= 1000 ? String(Math.round(value)) : size >= 10 ? value.toFixed(0) : value.toFixed(1);
}
// One chart: every run a line over the iterations, the delivered run drawn last and marked where the model was taken.
function duckCurveChart(curves, column, name) {
  const runs = curves.runs, all = runs.flatMap(r => r.points);
  const x0 = Math.min(...runs.map(r => r.first)), x1 = Math.max(...all.map(p => p[0]));
  const y0 = Math.min(0, ...all.map(p => p[column])), y1 = Math.max(...all.map(p => p[column]));
  const g = DUCK_CURVE, w = g.width - g.left - g.right, h = g.height - g.top - g.bottom;
  const px = v => (g.left + (x1 > x0 ? (v - x0) / (x1 - x0) : 0.5) * w).toFixed(1);
  const py = v => (g.top + h - (y1 > y0 ? (v - y0) / (y1 - y0) : 0.5) * h).toFixed(1);
  const mark = curves.delivered, chosen = mark ? runs.find(r => r.number === mark.run) : null;
  const line = (run, kind) => `<polyline class="duck-curve-${kind}" points="${run.points.map(p => `${px(p[0])},${py(p[column])}`).join(' ')}"/>`;
  let dot = '';
  if (chosen) {
    const at = chosen.points.reduce((best, p) => Math.abs(p[0] - mark.iteration) < Math.abs(best[0] - mark.iteration) ? p : best);
    dot = `<line class="duck-curve-at" x1="${px(mark.iteration)}" x2="${px(mark.iteration)}" y1="${g.top}" y2="${g.top + h}"/>`
      + `<circle class="duck-curve-dot" cx="${px(mark.iteration)}" cy="${py(at[column])}" r="3.5"/>`;
  }
  const label = `${name}：${runs.length} 次训练，迭代 ${x0} 到 ${x1}，数值 ${duckCurveNumber(y0)} 到 ${duckCurveNumber(y1)}`
    + (chosen ? `；交付的版本在第 ${mark.iteration} 次迭代` : '');
  return `<svg class="duck-curve" viewBox="0 0 ${g.width} ${g.height}" role="img" aria-label="${duckEsc(label)}">`
    + `<line class="duck-curve-axis" x1="${g.left}" x2="${g.left + w}" y1="${g.top + h}" y2="${g.top + h}"/>`
    + `<text class="duck-curve-tick" x="${g.left - 6}" y="${g.top + 4}" text-anchor="end">${duckCurveNumber(y1)}</text>`
    + `<text class="duck-curve-tick" x="${g.left - 6}" y="${g.top + h}" text-anchor="end">${duckCurveNumber(y0)}</text>`
    + `<text class="duck-curve-tick" x="${g.left}" y="${g.height - 6}">${x0}</text>`
    + `<text class="duck-curve-tick" x="${g.left + w}" y="${g.height - 6}" text-anchor="end">第 ${x1} 次迭代</text>`
    + runs.filter(r => r !== chosen).map(r => line(r, 'run')).join('') + (chosen ? line(chosen, 'chosen') : '') + dot + '</svg>';
}
function duckCurves(curves) {
  if (!curves || !Array.isArray(curves.runs) || !curves.runs.length) return '';
  const runs = curves.runs, mark = curves.delivered, chosen = mark ? runs.find(r => r.number === mark.run) : null;
  const first = Math.min(...runs.map(r => r.first)), last = Math.max(...runs.map(r => r.last));
  const sum = `有日志的训练 <b>${runs.length}</b> 次，迭代从第 <b>${first}</b> 次到第 <b>${last}</b> 次。`
    + (chosen ? `交付的版本出自 <b>${duckEsc(chosen.label)}</b> 的第 <b>${mark.iteration}</b> 次迭代（绿线和圆点）。` : '还没有交付的版本。')
    + (first > 0 ? `第 ${first} 次迭代之前的日志没有留下。` : '');
  const rows = runs.slice().reverse().map(r => { const end = r.points[r.points.length - 1];
    return `<tr${r === chosen ? ' data-chosen="true"' : ''}><td>${duckEsc(r.label)}${r === chosen ? ' · 交付的版本' : ''}</td><td>${r.first} – ${r.last}</td>`
      + `<td>${duckCurveNumber(end[1])}</td><td>${duckCurveNumber(end[2])}</td></tr>`; }).join('');
  return `<section class="duck-ev-curves" aria-label="训练曲线"><h4>训练曲线</h4><p class="duck-ev-sum">${sum}</p><div class="duck-curve-grid">`
    + DUCK_CURVE_PARTS.map(([column, name, hint]) => `<figure><figcaption><b>${name}</b><span>${hint}</span></figcaption>${duckCurveChart(curves, column, name)}</figure>`).join('')
    + `</div><details class="duck-curve-runs"><summary>每次训练的结束数值</summary><div class="table-wrap"><table class="duck-table"><thead><tr><th>训练</th><th>迭代</th><th>结束时的平均回报</th><th>结束时的回合长度</th></tr></thead><tbody>${rows}</tbody></table></div></details>`
    + (curves.source ? `<p class="duck-ev-none">数据来源：${duckEsc(curves.source)}。一条线是一次训练；后一次通常从前一次的某个检查点接着训练，所以迭代范围会重叠。</p>` : '') + '</section>';
}

function duckVersions(evidence) {
  return `<ol class="duck-ev-versions">${(evidence.versions || []).map(v => `<li data-current="${v.current ? 'true' : 'false'}"><div><b>${duckEsc(duckVersionName(v))}</b>`
    + `<span>${v.current ? (v.in_kit ? '随这个安装带来' : '这个安装里没有它的模型包') : '旧版本，不随这个安装带来'}</span></div>`
    + `<p>固定组 ${duckScore((v.acceptance || {}).fixed)} · 独立组 ${duckScore((v.acceptance || {}).independent)}${v.independent_from ? '（起姿 ' + duckEsc(v.independent_from) + ' 起）' : ''}`
    + `${v.seconds ? ' · ' + duckEsc(duckSeconds(v.seconds)) : ''} · ${duckEsc(v.device)}${v.steps ? ' · ' + duckEsc(duckSteps(v.steps)) + ' 步' : ''}</p></li>`).join('')}</ol>`;
}

// ---------------------------------------------------------------- issue #101: the real robot's runs, the ready-made actions, the show
const DUCK_REAL_KIND = {show: '整场演出', skill: '单独运行', check: '检查'};
const duckWhen = iso => { const t = new Date(iso); return Number.isFinite(t.getTime())
  ? `${t.getMonth() + 1} 月 ${t.getDate()} 日 ${String(t.getHours()).padStart(2, '0')}:${String(t.getMinutes()).padStart(2, '0')}` : ''; };
const duckUnit = (value, unit) => typeof value === 'number' ? `${Math.round(value * 10) / 10}${unit}` : '—';

// How a skill went on the real robot: the answer's `real` ({runs, passed, total, source, serial}) or nothing.
function duckReal(real) {
  if (!real || !Array.isArray(real.runs) || !real.runs.length) return '';
  const rows = real.runs.map(r => `<tr data-status="${duckEsc(r.status)}"><td>${duckEsc(duckWhen(r.started_at))}</td>`
    + `<td>${duckEsc(DUCK_REAL_KIND[r.kind] || r.kind)}${r.variant ? '（' + duckEsc(r.variant) + '）' : ''}</td>`
    + `<td><span class="duck-real-mark">${r.status === 'succeeded' ? '做完，没摔' : r.fell_at_s != null ? `第 ${duckEsc(r.fell_at_s)} 秒摔倒` : '没有做完'}</span></td>`
    + `<td>${duckUnit(r.seconds, ' 秒')}</td><td>${duckUnit(r.max_tilt_deg, '°')}</td><td>${duckUnit(r.battery_v, ' V')}</td><td>${duckUnit(r.hottest_servo_c, ' °C')}</td></tr>`).join('');
  return `<section class="duck-ev-ran" aria-label="真机记录"><h4>真机记录</h4><p class="duck-ev-sum">在真机上跑过 <b>${real.total}</b> 次，<b>${real.passed}</b> 次做完没摔。`
    + `${real.serial ? `真机序列号 ${duckEsc(real.serial)}。` : ''}</p>`
    + `<div class="table-wrap"><table class="duck-table"><thead><tr><th>时间</th><th>场合</th><th>结果</th><th>用时</th><th>最大倾斜</th><th>开跑前电压</th><th>舵机最高温度</th></tr></thead><tbody>${rows}</tbody></table></div>`
    + (real.source ? `<p class="duck-ev-none">数据来源：${duckEsc(real.source)}。真机上没有裁判，「做完，没摔」不等于通过验收。</p>` : '') + '</section>';
}

function duckActionRow(action, canRun, performing, bound, open) {
  return `<li class="duck-show duck-action" data-duck-show="${duckEsc(action.id)}"><div class="duck-show-main"><h3>${duckEsc(action.title)} <span class="duck-chip duck-factory">出厂动作</span></h3>`
    + `<p>${duckEsc(action.summary)}</p>${duckSkillLine(action, bound)}`
    + (action.packaged ? '' : '<p class="duck-note">这个安装里没有它的动作包。</p>')
    + `</div><div class="duck-show-actions">`
    + (action.packaged ? `<button type="button" class="button small" data-duck-run="${duckEsc(action.id)}" ${canRun && !performing ? '' : 'disabled'}>运行</button>` : '')
    + `<button type="button" class="button small secondary" data-duck-evidence="${duckEsc(action.id)}" aria-expanded="${open ? 'true' : 'false'}">真机记录</button></div></li>`;
}

function duckActions(kit, canRun, performing, bound, open) {
  const actions = Array.isArray(kit.actions) ? kit.actions : [];
  if (!actions.length) return '';
  return `<h3 class="duck-actions-title">出厂动作<span>机器人自带的控制策略，不是我们训练的；在仿真里同样是技能</span></h3>`
    + `<ul class="duck-shows">${actions.map(a => duckActionRow(a, canRun, performing, bound[a.id], a.id === open)).join('')}</ul>`;
}

// The duck's show and what the account has of it. `set`: the answer of `duck/set` (or of `duck/setup`), `busy`: being made.
function duckSetBlock(set, busy) {
  if (!set || !set.script) return '';
  const script = set.script, real = set.real;
  const acts = script.acts.map(a => `<li><b>${a.number}</b><span>${duckEsc(a.title)}</span><small>${a.skills.map(n => duckEsc((script.skills[n] || {}).title || n)).join(' → ')}</small></li>`).join('');
  const have = [[set.sim_robot_id, '仿真机器人'], [set.task_id, '演出任务'], [set.application_id, '演出应用'], [set.real_robot_id, '真机']]
    .map(([id, name]) => `<span class="duck-set-item" data-have="${id ? 'true' : 'false'}">${name}${id ? '：有' : '：还没有'}</span>`).join('');
  const done = set.sim_robot_id && set.task_id && set.application_id && (!real || !set.real_robot_id || set.imported >= real.runs);
  const notes = (set.notes || []).map(n => `<p class="duck-note">${duckEsc(n)}</p>`).join('');
  return `<section class="duck-set-box" aria-label="演出流程"><div class="duck-set-head"><div><span class="duck-eyebrow">演出流程</span><h3>${duckEsc(set.model)} ${duckEsc(script.title)}</h3>`
    + `<p>${duckEsc(script.about)}</p></div><button type="button" class="button" data-duck-setup ${busy ? 'disabled' : ''}>${busy ? '正在建立…' : done ? '再检查一次' : '建立演出任务'}</button></div>`
    + `<ol class="duck-set-acts">${acts}</ol><div class="duck-set-have">${have}</div>`
    + (real ? `<p class="duck-set-real">真机运行记录 <b>${real.runs}</b> 次${real.serial ? `（序列号 ${duckEsc(real.serial)}）` : ''}，已导入 <b>${set.imported || 0}</b> 次。`
      + `${set.real_robot_id ? '' : '在「我的机器人」里接入真机后再建立一次，记录会挂到它名下。'}</p>` : '')
    + notes + '</section>';
}

async function duckSetLoad() {
  const kit = duckKit().profile_id;
  try { const found = await api('duck/set', {kit}); if (duckKit().profile_id === kit) { duckState.set = found; duckDraw(); } } catch { duckState.set = null; }
}

// The panel of one model. `evidence`: the answer of `duck/evidence` (or `{show, loading}`), `training`: of `duck/training`.
function duckEvidenceBlock(evidence, training) {
  if (!evidence) return '';
  const title = (duckKit().shows.concat(duckKit().actions || []).find(s => s.id === evidence.show) || {}).title || evidence.title || evidence.show;
  const head = `<div class="duck-ev-head"><div><span class="duck-eyebrow">训练与验收</span><h3>${duckEsc(title)}</h3></div>`
    + '<button type="button" class="button small secondary" data-duck-evidence-close>收起</button></div>';
  if (evidence.loading) return `${head}<p class="duck-ev-none" role="status">正在读取这个模型的训练和验收记录…</p>`;
  if (evidence.error) return `${head}<p class="duck-ev-none">${duckEsc(evidence.error)}</p>`;
  const task = ((training && training.tasks) || []).find(t => t.id === evidence.show) || null;
  if (evidence.action) return head.replace('训练与验收', '出厂动作') + (duckReal(evidence.real) || '<p class="duck-ev-none">这个动作还没有真机记录。</p>');
  return head + '<div class="duck-ev-grid">'
    + `<section aria-label="训练过程"><h4>训练过程</h4>${duckTraining(evidence, task)}</section>`
    + `<section aria-label="验收结果"><h4>验收结果</h4>${duckAcceptance(evidence)}</section></div>`
    + duckCurves(evidence.curves) + duckReal(evidence.real)
    + `<section class="duck-ev-history" aria-label="历次版本"><h4>历次交付的版本</h4>${duckVersions(evidence)}</section>`;
}

function duckPart(name, html) {
  // A part is replaced only when what it shows changed: the picture, a video and a pressed button stay.
  const el = duckState.root.querySelector(`[data-duck-part="${name}"]`);
  if (el && duckState.drawn[name] !== html) { el.innerHTML = html; duckState.drawn[name] = html; return true; }
  return false;
}

function duckDraw() {
  if (!duckState.root) return;
  const kit = duckKit(), ducks = duckRobots(typeof state === 'object' ? state.robots : [], kit.adapter);
  if (!ducks.some(r => r.id === duckState.robot)) { duckState.robot = ducks.length ? ducks[0].id : ''; duckState.status = null; }
  duckPart('head', duckHead(kit));
  if (duckPart('stage', duckStage(kit, ducks))) {
    duckState.frame = 0;
    // The stage was drawn again (a duck was added or renamed): a replay that was showing is put back.
    if (duckState.replay) duckState.root.querySelector('.duck-video').src = duckState.replay;
  }
  const status = duckState.status, asked = duckState.asked;
  const performing = Boolean(asked) || Boolean(status && ['starting', 'running'].includes(status.state));
  const canRun = Boolean(duckState.robot) && Boolean(status && status.running);
  const bound = (duckState.robot && status && status.skills) || {};
  const open = duckState.evidence && duckState.evidence.show;
  duckPart('shows', `<ul class="duck-shows">${kit.shows.map(s => duckShowRow(s, canRun, performing, bound[s.id], s.id === open)).join('')}</ul>`
    + duckActions(kit, canRun, performing, bound, open));
  duckPart('set', duckSetBlock(duckState.set, duckState.setting));
  duckPart('evidence', duckEvidenceBlock(duckState.evidence, duckState.training));
  duckState.root.querySelector('[data-duck-part="evidence"]').hidden = !duckState.evidence;
  duckPart('training', duckTrainingBlock(duckState.training, Date.now() / 1000));
  duckLive();
}

function duckLive() {
  const root = duckState.root, kit = duckKit(), status = duckState.status;
  const line = root.querySelector('.duck-line');
  if (!line) return;
  const said = duckState.replay && duckState.replayLabel ? {text: duckState.replayLabel, tone: ''}
    : duckState.robot ? duckRunLine(status, duckState.asked, kit.shows) : {text: '', tone: ''};
  if (line.textContent !== said.text) line.textContent = said.text;
  line.dataset.tone = said.tone;
  const performing = Boolean(duckState.asked) || Boolean(status && ['starting', 'running'].includes(status.state));
  const progress = performing && status && !duckState.asked ? Math.round((status.progress || 0) * 100) : status && status.state === 'succeeded' ? 100 : 0;
  const bar = root.querySelector('.duck-progress');
  bar.setAttribute('aria-valuenow', String(progress));
  bar.firstElementChild.style.transform = `scaleX(${progress / 100})`;
  root.querySelector('[data-duck-stop]').hidden = !performing;
  root.querySelector('[data-duck-home]').hidden = performing || !(status && DUCK_ENDED.includes(status.state) && status.state !== 'succeeded');
  root.querySelector('[data-duck-live]').hidden = !duckState.replay;
  const video = root.querySelector('.duck-video'), frame = root.querySelector('.duck-frame');
  video.hidden = !duckState.replay;
  frame.hidden = Boolean(duckState.replay) || !duckState.robot || !(status && status.has_frame);
  if (duckState.robot) frame.dataset.orbit = 'robot:' + duckState.robot;      // issue #96: turned with the mouse (web/sim_orbit.js)
  if (!frame.hidden && !duckState.replay) {
    // One request at a time: the next picture is asked for when this one has arrived.
    if (!duckState.frameBusy) {
      duckState.frameBusy = true;
      const next = new Image();
      const done = () => { duckState.frameBusy = false; };
      next.onload = () => { frame.src = next.src; done(); };
      next.onerror = done;
      next.src = `/api/sims/frame?id=${encodeURIComponent(duckState.robot)}&t=${++duckState.frame}`;
    }
  }
}

// ---------------------------------------------------------------- asking
async function duckPoll() {
  clearTimeout(duckState.timer);
  const visible = duckState.root && duckState.root.isConnected && !document.hidden;
  if (visible && duckState.robot && !duckState.busy) {
    duckState.busy = true;
    const asked = duckState.robot;
    try {
      const status = await api('sims/duck/status', {robot_id: asked});
      if (asked === duckState.robot) {                // not when another duck was chosen meanwhile
        duckState.status = status;
        if (duckState.asked && status.run_id === duckState.asked.run_id) duckState.asked = null;
      }
    } catch (error) {
      if (asked === duckState.robot) {
        duckState.status = {running: false, state: 'error', run_id: '', error: error.message || '读取状态失败'};
        duckState.asked = null;
      }
    }
    duckState.busy = false;
    duckDraw();
  }
  const status = duckState.status;
  const lively = duckState.asked || (status && ['starting', 'running'].includes(status.state));
  duckState.timer = setTimeout(duckPoll, visible && lively ? DUCK_STATUS_MS : DUCK_IDLE_MS);
}

async function duckTrainingPoll() {
  clearTimeout(duckState.trainingTimer);
  if (duckState.root && duckState.root.isConnected && !document.hidden) {
    try {
      const kit = duckKit().profile_id;
      const training = await api('duck/training', {kit});
      if (kit === duckKit().profile_id) duckState.training = training;          // not when another duck was chosen meanwhile
      duckDraw();
    } catch { /* the block keeps what it had */ }
  }
  const soon = duckState.training && duckState.training.checking;
  duckState.trainingTimer = setTimeout(duckTrainingPoll, soon ? 2500 : DUCK_TRAINING_MS);
}

function duckPlay(source, label) {
  duckState.replay = source;
  duckState.replayLabel = label;
  const video = duckState.root.querySelector('.duck-video');
  video.src = source;
  duckDraw();
  video.play().catch(() => { /* the person presses play */ });
}

async function duckClick(event) {
  const target = event.target.closest('button');
  if (!target || !duckState.root.contains(target)) return;
  try {
    if (target.dataset.duckKit) {
      // Issue #101: another duck's skill models; what was shown of the first one is put away.
      if (target.dataset.duckKit === duckKit().profile_id) return;
      const video = duckState.root.querySelector('.duck-video');
      if (video) { video.pause(); video.removeAttribute('src'); }
      Object.assign(duckState, {kit: target.dataset.duckKit, robot: '', status: null, asked: null, replay: '', replayLabel: '', training: null, evidence: null, set: null});
      duckDraw();
      duckPoll();
      duckTrainingPoll();
      duckSetLoad();
      return;
    }
    if (target.dataset.duckRun) {
      duckState.replay = '';
      duckState.asked = {run_id: '', show: target.dataset.duckRun};
      duckDraw();
      duckState.asked = await api('sims/duck/perform', {robot_id: duckState.robot, show: target.dataset.duckRun});
      duckPoll();
    } else if (target.dataset.duckReplay) {
      duckPlay(`/api/duck/replay?show=${encodeURIComponent(target.dataset.duckReplay)}${duckKitQuery()}`, '');
    } else if (target.dataset.duckRecording) {
      // Issue #79: the recording of one accepted episode plays on the stage.
      const [show, group, seed] = target.dataset.duckRecording.split('|');
      const title = (duckKit().shows.find(s => s.id === show) || {}).title || show;
      duckPlay(`/api/duck/recording?show=${encodeURIComponent(show)}&group=${encodeURIComponent(group)}&seed=${encodeURIComponent(seed)}${duckKitQuery()}`,
        `录像：${title} · ${group === 'fixed' ? '固定组' : group === 'independent' ? '独立组' : group} · 起姿 ${seed}`);
      duckState.root.querySelector('.duck-stage').scrollIntoView({block: 'nearest', behavior: 'smooth'});
    } else if (target.dataset.duckEvidence) {
      const show = target.dataset.duckEvidence;
      if (duckState.evidence && duckState.evidence.show === show) { duckState.evidence = null; duckDraw(); return; }
      duckState.evidence = {show, loading: true};
      duckDraw();
      duckState.root.querySelector('[data-duck-part="evidence"]').scrollIntoView({block: 'nearest', behavior: 'smooth'});
      let found;
      try { found = await api('duck/evidence', {show, kit: duckKit().profile_id}); } catch (error) { found = {show, error: error.message || '没有读到这个模型的记录'}; }
      if (duckState.evidence && duckState.evidence.show === show) { duckState.evidence = found; duckDraw(); }
    } else if ('duckEvidenceClose' in target.dataset) {
      const show = duckState.evidence && duckState.evidence.show;
      duckState.evidence = null;
      duckDraw();
      const back = show && duckState.root.querySelector(`[data-duck-evidence="${CSS.escape(show)}"]`);
      if (back) back.focus();
    } else if ('duckLive' in target.dataset) {
      duckState.replay = '';
      duckState.replayLabel = '';
      const video = duckState.root.querySelector('.duck-video');
      video.pause();
      video.removeAttribute('src');
      duckDraw();
    } else if ('duckStop' in target.dataset || 'duckHome' in target.dataset) {
      duckState.asked = null;
      duckState.status = await api('sims/duck/stop', {robot_id: duckState.robot, home: 'duckHome' in target.dataset});
      duckDraw();
    } else if ('duckSetup' in target.dataset) {
      // Issue #101: the duck's whole set: a simulated robot with its skills, the show as a task and an application, the real runs.
      duckState.setting = true;
      duckDraw();
      try { duckState.set = await api('duck/setup', {kit: duckKit().profile_id}); } finally { duckState.setting = false; }
      await refresh(true);
      toast(duckState.set.missing && duckState.set.missing.length ? '已建立，有几个技能还没有装上' : '演出任务已经建立');
      duckDraw();
      duckPoll();
    } else if ('duckAdd' in target.dataset) {
      target.disabled = true;
      toast('正在启动仿真小鸭…');
      const robot = await api('sims', {profile_id: duckKit().profile_id, project_id: projectId || undefined});
      duckState.robot = robot.id;
      await refresh(true);
      toast('仿真小鸭已启动并连接');
      duckPoll();
    }
  } catch (error) {
    duckState.asked = null;
    target.disabled = false;
    toast(error.message || '没有完成');
    duckDraw();
  }
}

function duckRoot() {
  if (duckState.root) return duckState.root;
  const root = document.createElement('section');
  root.className = 'duck';
  root.setAttribute('aria-label', '技能模型');
  root.innerHTML = '<div data-duck-part="head"></div><div class="duck-body"><div data-duck-part="stage"></div><div data-duck-part="shows"></div></div>'
    + '<div class="duck-ev" data-duck-part="evidence" hidden></div><div class="duck-set" data-duck-part="set"></div>'
    + '<div class="duck-training" data-duck-part="training"></div>';
  root.addEventListener('click', duckClick);
  // A video that is taken out of the page and put back (a redraw) stops; it goes on if it was playing.
  root.addEventListener('playing', () => { duckState.playing = true; }, true);
  root.addEventListener('pause', event => { if (event.target.isConnected) duckState.playing = false; }, true);
  root.addEventListener('ended', () => { duckState.playing = false; }, true);
  root.addEventListener('change', event => {
    if (event.target.matches('.duck-pick')) { duckState.robot = event.target.value; duckState.status = null; duckState.asked = null; duckPoll(); }
  });
  duckState.root = root;
  return root;
}

// Put the kept block back into its place after the page was drawn again.
function duckMount() {
  const slot = document.querySelector('[data-duck-slot]');
  if (!slot) return;
  const root = duckRoot();
  if (root.parentNode !== slot) {
    slot.replaceChildren(root);
    duckDraw();
    if (duckState.replay && duckState.playing) root.querySelector('.duck-video').play().catch(() => {});
    duckPoll();
    duckTrainingPoll();
    duckSetLoad();
  } else {
    duckDraw();
  }
}

if (typeof views === 'object' && typeof document === 'object' && document.querySelector) {
  const base = views[DUCK_ROUTE];
  views[DUCK_ROUTE] = () => {
    const html = base();
    const kit = duckKit();
    if (!state.user || !(kit.shows || []).length) return html;
    return uxInsertAfterHead(html, '<div data-duck-slot></div>');
  };
  new MutationObserver(duckMount).observe(document.getElementById('main'), {childList: true});
  document.addEventListener('visibilitychange', () => { if (!document.hidden && duckState.root && duckState.root.isConnected) { duckPoll(); duckTrainingPoll(); } });
  if (location.hash.slice(1) === DUCK_ROUTE && typeof route === 'function') route();
}
