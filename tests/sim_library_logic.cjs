// Pure-logic checks of web/sim_library.js (issue #98): the library's brands and models in 「添加仿真机器人」.
//   node tests/sim_library_logic.cjs        (from the repository root)
const {readFileSync} = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');

const sandbox = {};
vm.createContext(sandbox);
const names = '({spCatalog, spFollow, spPreview, spPicture, spTypeTiles, spModelOptions, rcPicture, slNote, slPreview, slPicture, slKeep, slIsLibrary})';
const sl = vm.runInContext(readFileSync('web/robot_catalog.js', 'utf8') + '\n' + readFileSync('web/sim_profiles.js', 'utf8') + '\n' +
  readFileSync('web/sim_library.js', 'utf8') + '\n;' + names, sandbox);

let checks = 0;
const ok = (condition, what) => { assert.ok(condition, what); checks += 1; };
const same = (actual, expected, what) => { assert.equal(JSON.stringify(actual), JSON.stringify(expected), what); checks += 1; };

const TYPES = [{id: 'manipulator', name: '机械臂'}, {id: 'wheel_legged', name: '轮足机器狗'}, {id: 'quadruped', name: '四足机械狗'},
  {id: 'biped', name: '双足机器人'}, {id: 'other', name: '其他'}];
const row = (id, vendor, model, type, more = {}) => ({id, vendor, model, type, image: '', builtin: false, available: true, problem: '', ...more});
const raw = {types: TYPES, library: {state: 'ready', problem: '', count: 3}, profiles: [
  row('unitree-go2', '宇树科技', 'Go2', 'quadruped', {image: 'unitree-go2'}),
  row('library:a', '宇树科技', 'Go1', 'quadruped', {library: true}),
  row('library:b', '智身科技', '钢镚 L1', 'quadruped', {library: true}),
  row('library:c', 'Beam Works', 'Arm-6', 'manipulator', {library: true}),
]};
const catalog = sl.spCatalog(raw);

// ---- the library's entries are ordinary entries of the dialog
ok(sl.spTypeTiles(catalog, 'quadruped').includes('3 款'), 'a type counts the library models with the built-in ones');
ok(sl.spModelOptions(catalog, 'quadruped', '宇树科技', 'unitree-go2').includes('library:a'), 'a brand lists its library models after the built-in ones');
same(sl.spFollow(catalog, 'manipulator', ''), {type: 'manipulator', vendor: 'Beam Works', profile: 'library:c'}, 'a type with library models only opens on one');
ok(sl.slIsLibrary(catalog, 'library:a') && !sl.slIsLibrary(catalog, 'unitree-go2') && !sl.slIsLibrary(catalog, 'nothing'), 'which entries are from the library');

// ---- how one is shown
const base = (c, choice) => 'BASE ' + choice.profile;
const shown = sl.slPreview(catalog, {type: 'quadruped', vendor: '宇树科技', profile: 'library:a'}, base, sl.rcPicture, sl.spPicture);
ok(shown.includes('宇树科技 · Go1') && shown.includes('资料库里这个型号的机器人模型') && shown.includes('从云平台取'), 'a library entry says where its model comes from');
ok(shown.includes('/robot_images/unitree-go1.webp'), 'with the picture of its model when the list of brands and models has one');
const plain = sl.slPreview(catalog, {type: 'manipulator', vendor: 'Beam Works', profile: 'library:c'}, base, sl.rcPicture, sl.spPicture);
ok(plain.includes('/robot_images/type-manipulator.svg'), 'else with the drawing of its type');
same(sl.slPreview(catalog, {type: 'quadruped', vendor: '宇树科技', profile: 'unitree-go2'}, base, sl.rcPicture, sl.spPicture), 'BASE unitree-go2',
  'a built-in profile is shown as before');
same(sl.slPreview(catalog, {type: 'other', vendor: '', profile: ''}, base, sl.rcPicture, sl.spPicture), 'BASE ', 'and so is no choice at all');
ok(sl.slPreview(sl.spCatalog({types: TYPES, profiles: [row('library:x', '<b>', '"m"', 'other', {library: true})]}),
  {type: 'other', vendor: '<b>', profile: 'library:x'}, base, null, sl.spPicture).includes('&lt;b&gt; · &quot;m&quot;'), 'names are escaped');

// ---- the line under the choices
same(sl.slNote({library: {state: 'ready', count: 3}}), '其中 3 款用的是资料库里的机器人模型，添加时从云平台取。', 'how many come from the library');
same(sl.slNote({library: {state: 'ready', count: 0}}), '资料库里还没有别的品牌型号的机器人模型。', 'none');
ok(sl.slNote({library: {state: 'signed_out'}}).includes('登录云平台后'), 'signed out');
ok(sl.slNote({library: {state: 'loading'}}).includes('正在读取'), 'while the list is fetched');
same(sl.slNote({library: {state: 'failed', problem: '云平台没有答复', count: 2}}), '资料库里的品牌型号这次没有读到：云平台没有答复；列出的是上次读到的 2 款。', 'a list that was not read');
same(sl.slNote({library: {state: 'failed', count: 0}}), '资料库里的品牌型号这次没有读到。', 'and none from before');
same(sl.slNote({}), '', 'a backend from before this issue says nothing');

// ---- the choice after the list changed
const choice = {type: 'quadruped', vendor: '智身科技', profile: 'library:b'};
same(sl.slKeep(catalog, choice, sl.spFollow), choice, 'a choice that is still there stays');
const without = sl.spCatalog({...raw, profiles: raw.profiles.filter(p => p.id !== 'library:b')});
same(sl.slKeep(without, choice, sl.spFollow), {type: 'quadruped', vendor: '宇树科技', profile: 'unitree-go2'}, 'one that is gone gives way to the first of its type');

console.log(`sim_library_logic: ${checks} checks passed`);
