'use strict';
// Issue #78, the user's comment of 2026-11-28: 「资料库中页面排版和添加机器人保持一致，先选择类型，然后选择品牌型号，
// 然后筛选出来结果。现在太凌乱了」. With the public library the 资料库 page offered every brand and model as one wall
// of buttons (issue #77's row). It now chooses the way 「添加仿真机器人」 does (web/sim_profiles.js): a type, then a
// brand, then a model; the materials listed below are that model's.
//
// Loaded after web/model_library.js; replaces its `mlProductsBar` (the row) and reuses its choice (`mlSelect`,
// `mlChosen`, `mlChoices`, `mlKey`, `mlRemember`), the catalogue of web/robot_catalog.js for the type and the
// spelling of a brand, and the look of the dialog (`.sp-types`, `.sp-pick` of web/sim_profiles.css).

const LK_TYPES = [{id: 'manipulator', name: '机械臂'}, {id: 'wheel_legged', name: '轮足机器狗'}, {id: 'quadruped', name: '四足机械狗'},
  {id: 'biped', name: '双足机器人'}, {id: 'other', name: '其他'}];           // brainos/sim_profiles.py TYPES, in that order
const LK_PICTURES = {manipulator: 'type-manipulator.svg', wheel_legged: 'type-wheel-legged.svg', quadruped: 'type-quadruped.svg',
  biped: 'type-humanoid.svg', other: 'type-other.svg'};
// A family a robot or a material may carry that is not one of the five types.
const LK_FAMILY = {humanoid: 'biped', wheeled: 'other', mobile: 'other', custom: 'other'};
let lkType = '';                        // a type chosen while no brand and model is

// ---------------------------------------------------------------- pure
const lkEsc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));

// The type a brand and model is listed under: the catalogue's when it knows the model, else its own label.
function lkTypeOf(product) {
  const listed = typeof rcTypeFor === 'function' ? rcTypeFor(product.vendor, product.model) : '';
  const own = String(product.family || product.body_type || '');
  const type = listed || LK_FAMILY[own] || own;
  return LK_TYPES.some(t => t.id === type) ? type : 'other';
}

// The brand as the catalogue writes it ("zs" and "智身" are 智身科技); a brand it does not know, as written.
function lkBrand(product) {
  const listed = typeof rcListed === 'function' ? rcListed(product.vendor) : null;
  return listed ? listed.vendor : String(product.vendor).trim();
}

// The products of a type, by brand: [{brand, products}] in the order the products come (the account's robots first).
function lkBrands(products, type) {
  const brands = new Map();
  for (const product of products) {
    if (lkTypeOf(product) !== type) continue;
    const brand = lkBrand(product);
    if (!brands.has(brand)) brands.set(brand, []);
    brands.get(brand).push(product);
  }
  return [...brands].map(([brand, list]) => ({brand, products: list}));
}

// What follows from a type (and a brand): the first brand of the type (or the one given), and its first model.
function lkFollow(products, type, brand) {
  const brands = lkBrands(products, type);
  const found = brands.find(b => b.brand === brand) || brands[0];
  return found ? found.products[0] : null;
}

function lkFacts(product) {
  const count = Number(product.materials) || 0, robots = (product.robots || []).length;
  return [count ? `${count} 份资料` : '还没有资料', robots ? '你的机器人' : '', product.usable_models ? '有仿真模型' : '']
    .filter(Boolean).join(' · ');
}

// The picker: {type, brand, key} chosen (key = mlKey of the brand and model); products = the brands and models offered.
function lkPicker(products, chosen) {
  const tiles = LK_TYPES.map(t => {
    const count = lkBrands(products, t.id).reduce((n, b) => n + b.products.length, 0);
    return `<label class="sp-type lk-type"><input type="radio" name="lk_type" value="${t.id}"${t.id === chosen.type ? ' checked' : ''}>` +
      `<img src="/robot_images/${LK_PICTURES[t.id]}" alt="" width="40" height="40">` +
      `<b>${t.name}</b><small>${count ? count + ' 款' : '暂无'}</small></label>`;
  }).join('');
  const brands = chosen.type ? lkBrands(products, chosen.type) : [];
  const brand = brands.find(b => b.brand === chosen.brand);
  const brandOptions = !chosen.type ? '<option value="" selected>先选类型</option>'
    : !brands.length ? '<option value="" selected>这个类型还没有资料</option>'
      : (brand ? '' : '<option value="" selected>选择品牌</option>') + brands.map(b =>
        `<option value="${lkEsc(b.brand)}"${b === brand ? ' selected' : ''}>${lkEsc(b.brand)}（${b.products.length} 款）</option>`).join('');
  const modelOptions = !brand ? '<option value="" selected>先选品牌</option>'
    : (brand.products.some(p => mlKey(p) === chosen.key) ? '' : '<option value="" selected>选择型号</option>') +
      brand.products.map(p => `<option value="${lkEsc(mlKey(p))}"${mlKey(p) === chosen.key ? ' selected' : ''}>` +
        `${lkEsc(p.model)}（${lkEsc(lkFacts(p))}）</option>`).join('');
  return `<div class="lk" id="ml-picker" role="group" aria-label="选择品牌型号">` +
    `<fieldset class="sp-types lk-types"><legend>类型</legend>${tiles}</fieldset>` +
    '<div class="sp-pick lk-pick">' +
    `<label class="field">品牌<select data-lk="brand" aria-label="品牌"${chosen.type && brands.length ? '' : ' disabled'}>${brandOptions}</select></label>` +
    `<label class="field">型号<select data-lk="model" aria-label="型号"${brand ? '' : ' disabled'}>${modelOptions}</select></label>` +
    '</div></div>';
}

// ---------------------------------------------------------------- on the page
function lkChosen() {
  const product = typeof mlChosen === 'function' ? mlChosen() : null;
  return product ? {type: lkTypeOf(product), brand: lkBrand(product), key: mlKey(product)} : {type: lkType, brand: '', key: ''};
}

function lkShow(product) {
  if (!product) return;
  lkType = lkTypeOf(product);
  mlRemember(mlKey(product));
  mlSelect(product);
}

function lkChanged(target) {
  const products = mlChoices(), chosen = lkChosen();
  if (target.name === 'lk_type') {
    lkType = target.value;
    const first = lkFollow(products, target.value, '');
    if (first) return lkShow(first);
    mlSelect(null);                       // a type with nothing: no brand and model, and the list says why
    return undefined;
  }
  if (target.dataset.lk === 'brand') return lkShow(lkFollow(products, chosen.type, target.value));
  if (target.dataset.lk === 'model') return lkShow(products.find(p => mlKey(p) === target.value));
  return undefined;
}

function lkInstall() {
  if (typeof mlPick === 'function') {
    // When the list is read again, web/model_library.js picks the brand and model to show: the one chosen, else the
    // one remembered in this browser, else the only one. Once a type is chosen on the page, only one of that type
    // may be picked: choosing a type with nothing must not jump back to the type of the one remembered.
    const basePick = mlPick;
    mlPick = (products, selected, remembered) => {
      const key = basePick(products, selected, remembered);
      if (!lkType || !key) return key;
      const product = products.find(p => mlKey(p) === key);
      return product && lkTypeOf(product) === lkType ? key : '';
    };
  }
  if (typeof mlProductsBar !== 'function') return;
  const baseBar = mlProductsBar;
  mlProductsBar = () => {
    const products = mlChoices();
    return products.length ? lkPicker(products, lkChosen()) : baseBar();
  };
}
if (typeof document !== 'undefined') {
  lkInstall();
  document.addEventListener('change', e => {
    if (e.target.matches?.('#ml-picker input[name="lk_type"], #ml-picker select[data-lk]')) lkChanged(e.target);
  });
}
