// Pure-logic checks of web/robot_detail.js (issue #103): what a capability row, a skill row, the line
// about the robot and a fold say, and that names from a device never reach the page as markup.
//   node tests/robot_detail_logic.cjs
const {load, checker, HOSTILE, escaped, h} = require('./cloud_skills_logic_helper.cjs');

const stored = {};
const {page} = load(['web/robot_detail.js'], ['capRow', 'capabilitySection', 'installedSkillsSection', 'robotDetailStrip',
  'rdFold', 'rdFoldRemember', 'rdFoldsOpen'], {
  sessionStorage: {getItem: k => stored[k] ?? null, setItem: (k, v) => { stored[k] = String(v); }},
  status: s => `<span class="status">${s}</span>`, simBadge: () => '<span class="status blue">仿真</span>',
  robotEstop: r => ({latched: Boolean(r.latched)}), familyNames: {quadruped: '四足'},
  skillRunStatusButton: () => '', skillRunButton: (robot, s) => `<button data-action="sim-run" data-id="${h(s.id)}">运行</button>`,
  skillRunIsSim: robot => Boolean(robot.sim),
});
const counted = checker(), {check, includes, excludes} = counted;
const count = (html, part) => html.split(part).length - 1;

const cap = (changes = {}) => ({id: 'base.navigate_to', title: '导航到目标', does: '自己走到你指定的目标位置。', description: 'Navigate to a pose',
  kind_name: '持续动作', safety: 'motion', safety_name: '会产生运动 · 需现场授权', standard: true, mandatory: false, params: [], ...changes});

// ---------------------------------------------------------------- a capability row
let html = page.capRow(cap());
includes(html, '<b>导航到目标</b>', 'the name leads');
includes(html, '<span class="cap-plain">持续动作</span>', 'the kind is plain text');
includes(html, 'class="status warn"', 'a capability that moves the robot is the coloured one');
includes(html, '<details class="tech-detail cap-tech">', 'the ID stays under 技术细节');
check(html.indexOf('cap-tags') < html.indexOf('cap-does'), true, 'kind and safety sit on the name line');
html = page.capRow(cap({safety: 'none', safety_name: '不产生运动', mandatory: true}));
includes(html, '<span class="cap-plain">不产生运动</span>', 'no movement: said, not coloured');
excludes(html, 'class="status good"', 'no green badge on every row');
includes(html, '必备', 'a mandatory capability says so');
includes(page.capRow(cap({safety: '', safety_name: ''})), '安全级未知', 'an unknown safety class is flagged');
check(escaped(page.capRow(cap({title: HOSTILE, does: HOSTILE, kind_name: HOSTILE, safety_name: HOSTILE, id: HOSTILE}))), true, 'a device cannot write markup');

// ---------------------------------------------------------------- the capability section
const caps = (rows, changes = {}) => ({rows, source_name: '设备清单', local_spec_version: '1.3', spec_version: '1.3', note: '', ...changes});
html = page.capabilitySection(caps([cap(), cap({safety: 'none', safety_name: '不产生运动'})]));
includes(html, '它能做什么 <span class="badge-count">2</span>', 'the head counts the capabilities');
includes(html, '其中 1 项会让机器人运动', 'how many move the robot');
excludes(html, 'class="notice', 'nothing boxed when there is nothing to warn about');
includes(page.capabilitySection(caps([cap({safety: 'none'})])), '这些能力都不会让机器人运动', 'none moves: said so');
html = page.capabilitySection(caps([cap()], {spec_version: '1.2'}));
includes(html, '设备按能力标准 v1.2 声明，本机为 v1.3', 'another version of the standard is still said');
excludes(html, 'class="notice', 'as a note under 技术细节, not as a warning box');

// ---------------------------------------------------------------- installed skills
const skill = (changes = {}) => ({id: 'patrol', version: '0.1.0', title: '巡逻', summary: '沿固定路线走一圈。', compatible: true,
  requires: [{id: 'base.navigate_to', title: '导航到目标'}], ...changes});
const robot = (changes = {}) => ({id: 'robot-1', name: '一号', status: 'connected', family: 'quadruped', sim: {}, ...changes});
html = page.installedSkillsSection(robot(), {available: true, items: []});
includes(html, 'id="robot-skills"', 'the head other scripts add their buttons to');
includes(html, '这台机器人还没有安装技能包', 'no skill: one line');
excludes(html, 'class="empty"', 'not a large empty block');
includes(html, 'data-action="skillpkg-open"', 'with the way to install one');
html = page.installedSkillsSection(robot(), {available: true, items: [skill(), skill({id: 'wave', title: '挥手', compatible: false})]});
check(count(html, 'class="contract-line rd-skill"'), 2, 'one row per skill');
includes(html, 'patrol@0.1.0', 'named with its version');
includes(html, 'data-action="sim-run" data-id="patrol"', 'each with its run button');
includes(html, '与当前本体不兼容', 'an incompatible one is flagged');
excludes(html, '导航到目标', 'what a skill needs is not repeated on the row');
excludes(html, '在真机上运行技能前', 'a simulated robot is not warned about site safety');
includes(page.installedSkillsSection(robot({sim: null}), {available: true, items: [skill()]}), '在真机上运行技能前要确认现场安全', 'a real robot is');
includes(page.installedSkillsSection(robot(), {available: false, items: [], error: '读不到'}), '读不到', 'unreadable: the reason');
check(escaped(page.installedSkillsSection(robot(), {available: true, items: [skill({title: HOSTILE, summary: HOSTILE, id: HOSTILE})]})), true,
  'a skill package cannot write markup');

// ---------------------------------------------------------------- the line about the robot
html = page.robotDetailStrip(robot(), {vendor: '智身科技', model: '钢镚 L2-U'}, true);
includes(html, '<b>品牌 / 型号</b>智身科技 钢镚 L2-U', 'brand and model in one place');
includes(html, '仿真', 'a simulated robot says so beside the connection');
includes(html, 'data-action="detail-robots"', '重新读取 is on the line');
includes(html, 'data-action="robot-connect"', '连接检查 is on the line');
excludes(html, 'detail-meta', 'no grid of boxes');
excludes(html, '一号', 'the name is in the dialog head only');
includes(page.robotDetailStrip(robot({latched: true}), {}, false), '急停已锁存', 'a latched e-stop is on the line');
includes(page.robotDetailStrip(robot(), {}, false), '<b>品牌 / 型号</b>—', 'nothing known: a dash');
check(escaped(page.robotDetailStrip(robot(), {vendor: HOSTILE, model: HOSTILE}, false)), true, 'a device cannot write markup');

// ---------------------------------------------------------------- folds
html = page.rdFold('remote', '远程调用', '由机器人的主人逐个技能打开', '<p>x</p>');
includes(html, '<details class="rd-fold" data-rd-fold="remote">', 'closed at first');
includes(html, '<summary><b>远程调用</b><span>由机器人的主人逐个技能打开</span></summary>', 'its name and a few words');
page.rdFoldRemember('remote', true);
page.rdFoldRemember('models', true);
includes(page.rdFold('remote', '远程调用', '', ''), ' open>', 'a fold a person opened is drawn open again');
check(page.rdFoldsOpen(), ['remote', 'models'], 'what is open is kept');
page.rdFoldRemember('remote', false);
check(page.rdFoldsOpen(), ['models'], 'closing forgets it');
excludes(page.rdFold('remote', '远程调用', '', ''), ' open>', 'and it is drawn closed');
stored['brain-robot-detail-folds'] = 'not json';
check(page.rdFoldsOpen(), [], 'a broken note is no folds open');
check(escaped(page.rdFold('k', HOSTILE, HOSTILE, '')), true, 'a section name cannot write markup');

console.log(`robot_detail_logic: ${counted.checks} checks passed`);
