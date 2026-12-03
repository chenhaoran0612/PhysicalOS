// Pure-logic checks of web/library_picker.js (issue #78, comment of 2026-11-28): the 资料库 page chooses a type, a
// brand and a model, as 「添加仿真机器人」 does.
//   node tests/library_picker_logic.cjs
const {readFileSync} = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');

// What web/model_library.js gives the picker (its key), and the catalogue of web/robot_catalog.js.
const mlKey = product => (product ? (String(product.vendor).trim().replace(/\s+/g, ' ') + '\n' +
  String(product.model).trim().replace(/\s+/g, ' ')).toLowerCase() : '');
const sandbox = {rmInputs: () => '', mlKey};
vm.createContext(sandbox);
vm.runInContext(readFileSync('web/combo.js', 'utf8') + '\n' + readFileSync('web/robot_catalog.js', 'utf8') + '\n' +
  readFileSync('web/library_picker.js', 'utf8'), sandbox);
const lk = vm.runInContext('({lkTypeOf, lkBrand, lkBrands, lkFollow, lkPicker, LK_TYPES})', sandbox);

let checks = 0;
const same = (actual, expected, what) => { assert.equal(JSON.stringify(actual), JSON.stringify(expected), what); checks += 1; };
const ok = (condition, what) => { assert.ok(condition, what); checks += 1; };

// ---- the type a brand and model is listed under
same(lk.LK_TYPES.map(t => t.name), ['机械臂', '轮足机器狗', '四足机械狗', '双足机器人', '其他'], 'the five types of 添加仿真机器人, in its order');
same(lk.lkTypeOf({vendor: '宇树科技', model: 'G1', body_type: 'other'}), 'biped', 'the catalogue knows the G1: a biped, whatever the label');
same(lk.lkTypeOf({vendor: 'zs', model: 'L2U', family: 'quadruped'}), 'wheel_legged', 'another spelling of a catalogue model');
same(lk.lkTypeOf({vendor: '幻尔科技', model: 'WonderDuck', body_type: 'other'}), 'other', 'WonderDuck is of 其他');
same(lk.lkTypeOf({vendor: '某厂', model: 'X', family: 'humanoid'}), 'biped', 'an unknown model by its own family');
same(lk.lkTypeOf({vendor: '某厂', model: 'X', family: 'custom'}), 'other', 'a family that is no type is 其他');
same(lk.lkTypeOf({vendor: '某厂', model: 'X'}), 'other', 'nothing known: 其他');

// ---- brands: the catalogue's spelling; the products' order
same(lk.lkBrand({vendor: 'zs'}), '智身科技', 'zs is 智身科技');
same(lk.lkBrand({vendor: ' 某厂 '}), '某厂', 'an unknown brand as written');
const products = [
  {vendor: 'zs', model: 'L2U', family: 'wheel_legged', robots: ['L2U 一号'], materials: 0},
  {vendor: '宇树科技', model: 'Z1', body_type: 'manipulator', materials: 2},
  {vendor: '智身科技', model: '钢镚 L2-U', body_type: 'wheel_legged', materials: 1, usable_models: 1},
  {vendor: '宇树科技', model: 'R1-7A', body_type: 'manipulator', materials: 19},
  {vendor: 'Franka Robotics', model: 'Panda', body_type: 'manipulator', materials: 1},
];
const arms = lk.lkBrands(products, 'manipulator');
same(arms.map(b => [b.brand, b.products.map(p => p.model)]), [['宇树科技', ['Z1', 'R1-7A']], ['Franka Robotics', ['Panda']]], 'arms by brand, in order');
same(lk.lkBrands(products, 'wheel_legged').map(b => [b.brand, b.products.length]), [['智身科技', 2]], 'two spellings of a brand are one brand');
same(lk.lkBrands(products, 'quadruped'), [], 'no quadruped here');
same(lk.lkFollow(products, 'manipulator', '').model, 'Z1', 'a type opens on its first brand and model');
same(lk.lkFollow(products, 'manipulator', 'Franka Robotics').model, 'Panda', 'a brand opens on its first model');
same(lk.lkFollow(products, 'manipulator', 'gone').model, 'Z1', 'a brand that is not there: the first one');
same(lk.lkFollow(products, 'quadruped', ''), null, 'an empty type: nothing');

// ---- the markup
{
  const none = lk.lkPicker(products, {type: '', brand: '', key: ''});
  ok(!none.includes('checked'), 'nothing chosen: no type checked');
  ok(/data-lk="brand" aria-label="品牌" disabled>/.test(none) && none.includes('先选类型'), 'no type: the brand cannot be chosen yet');
  ok(none.includes('<b>机械臂</b><small>3 款</small>') && none.includes('<b>轮足机器狗</b><small>2 款</small>') &&
     none.includes('<b>四足机械狗</b><small>暂无</small>'), 'each type says how many brands and models it has');
  const chosen = lk.lkPicker(products, {type: 'manipulator', brand: '宇树科技', key: mlKey(products[3])});
  ok(chosen.includes('value="manipulator" checked'), 'the type is checked');
  ok(chosen.includes('<option value="宇树科技" selected>宇树科技（2 款）</option>'), 'the brand is chosen, with how many models');
  ok(chosen.includes('selected>R1-7A（19 份资料）</option>'), 'the model is chosen, with how many materials');
  ok(chosen.includes('>Z1（2 份资料）</option>'), 'the other models of the brand are offered');
  const robot = lk.lkPicker(products, {type: 'wheel_legged', brand: '智身科技', key: mlKey(products[0])});
  ok(robot.includes('>L2U（还没有资料 · 你的机器人）</option>') && robot.includes('>钢镚 L2-U（1 份资料 · 有仿真模型）</option>'),
     'a robot of the account and a model with a simulation model say so');
  const empty = lk.lkPicker(products, {type: 'quadruped', brand: '', key: ''});
  ok(empty.includes('这个类型还没有资料') && /data-lk="brand" aria-label="品牌" disabled>/.test(empty), 'an empty type says so');
  ok(lk.lkPicker([{vendor: '<b>x', model: '"y', body_type: 'other'}], {type: 'other', brand: '<b>x', key: ''}).includes('&lt;b&gt;x（1 款）'),
     'names are text');
}

// ---- a type chosen on the page limits what the list picks again (it jumped back from an empty type: WebKit, 0.21.24)
{
  // web/model_library.js's own pick: the one chosen, else the one remembered, else the only one.
  vm.runInContext(`var mlPick = function (products, selected, remembered) {
    const keys = products.map(mlKey);
    if (selected && keys.includes(selected)) return selected;
    if (remembered && keys.includes(remembered)) return remembered;
    return products.length === 1 ? keys[0] : '';
  }; lkInstall();`, sandbox);
  const pick = (type, list, selected, remembered) => vm.runInContext('lkType = ' + JSON.stringify(type) + '; mlPick', sandbox)(list, selected, remembered);
  const biped = {vendor: '示例人形', model: 'HB-1', body_type: 'biped'}, arm = products[1];
  same(pick('', [biped, arm], '', mlKey(biped)), mlKey(biped), 'a fresh page opens on the one remembered');
  same(pick('quadruped', [biped, arm], '', mlKey(biped)), '', 'after choosing an empty type the remembered one of another type is not picked');
  same(pick('quadruped', [biped], '', ''), '', 'nor the only one there is');
  same(pick('biped', [biped, arm], '', mlKey(biped)), mlKey(biped), 'one of the chosen type is still picked');
  same(pick('manipulator', [biped, arm], mlKey(arm), mlKey(biped)), mlKey(arm), 'the one chosen of that type stays');
}

console.log(`library_picker_logic: ${checks} checks passed`);
