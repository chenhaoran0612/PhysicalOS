'use strict';
// Issue #98: 「添加仿真机器人」 also offers every brand and model the library has a robot model for.
//
// The built-in profiles (web/sim_profiles.js, issue #54) are the nine the app is packaged with. The backend
// adds one entry per brand and model the cloud library keeps a usable robot model for (brainos/sim_library.py):
// they come in the same list (`state.sim_catalog.profiles`, marked `library`), so the dialog of
// web/sim_profiles.js lists them without a change. This file
//   * asks for a fresh list when the dialog opens (the state only carries what was fetched last) and draws the
//     choices again when it arrives;
//   * says under the choices where the library's part of the list stands (signed out, not read, how many);
//   * shows a library entry with the picture of its model and says how it is simulated.
// web/sim_profiles.js is not edited: its functions are wrapped after it has installed itself.

const SL_LOADING = '正在读取资料库里有机器人模型的品牌型号…';
const SL_SIGNED_OUT = '登录云平台后，资料库里有机器人模型的品牌型号也可以添加（一百多款）。';
const SL_WAIT = '正在从资料库取这个型号的机器人模型并启动仿真…第一次添加一个型号可能需要一两分钟';

// ---------------------------------------------------------------- pure
const slEsc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const slIsLibrary = (catalog, id) => !!((catalog.profiles || []).find(p => p.id === id) || {}).library;

// The line under the choices: where the library's part of the list stands.
function slNote(catalog) {
  const library = (catalog && catalog.library) || {};
  if (library.state === 'signed_out') return SL_SIGNED_OUT;
  if (library.state === 'loading') return SL_LOADING;
  if (library.state === 'failed') return '资料库里的品牌型号这次没有读到' + (library.problem ? '：' + library.problem : '') + (library.count ? `；列出的是上次读到的 ${library.count} 款。` : '。');
  if (library.state === 'ready') return library.count ? `其中 ${library.count} 款用的是资料库里的机器人模型，添加时从云平台取。` : '资料库里还没有别的品牌型号的机器人模型。';
  return '';
}

// The picture of a library entry: its model's picture when the list of brands and models has one, else its type's drawing.
function slPicture(profile, picture, fallback) {
  const found = typeof picture === 'function' ? picture({product: {vendor: profile.vendor, model: profile.model}, family: profile.type}) : null;
  return found && found.exact ? found.src : fallback;
}

function slPreview(catalog, choice, base, picture, typePicture) {
  const profile = (catalog.profiles || []).find(p => p.id === choice.profile);
  if (!profile || !profile.library) return base(catalog, choice);
  return `<img src="${slEsc(slPicture(profile, picture, typePicture(profile)))}" alt="${slEsc(profile.vendor + ' ' + profile.model)}" width="120" height="120">` +
    `<div><b>${slEsc(profile.vendor)} · ${slEsc(profile.model)}</b><p>按资料库里这个型号的机器人模型在 MuJoCo 里仿真，模型在添加时从云平台取；` +
    '从模型文件写的零位姿态开始，行走直接移动机身，不模拟步态。</p></div>';
}

// The choice to show after the list changed: the same one when it is still there, else what follows from its type and brand.
function slKeep(catalog, choice, follow) {
  return (catalog.profiles || []).some(p => p.id === choice.profile && p.available) ? choice : follow(catalog, choice.type, choice.vendor);
}

// ---------------------------------------------------------------- the dialog
// Nothing is replaced under the person's hands: the counts, the two lists and the preview are filled in where
// they are, and a list that is open (it has the focus) is left alone; it is filled the next time a choice changes,
// from the same list (`state.sim_catalog`).
function slDraw(formEl, catalog, choice) {
  const tiles = document.createElement('div');
  tiles.innerHTML = spTypeTiles(catalog, choice.type);
  const counts = [...tiles.querySelectorAll('.sp-type')].map(tile => tile.querySelector('small')?.textContent || '');
  formEl.querySelectorAll('.sp-types .sp-type small').forEach((small, index) => { if (counts[index] !== undefined) small.textContent = counts[index]; });
  const vendor = formEl.querySelector('[name="sim_vendor"]'), model = formEl.querySelector('[name="profile_id"]');
  const busy = [vendor, model].includes(document.activeElement);
  if (!busy) {
    vendor.innerHTML = spVendorOptions(catalog, choice.type, choice.vendor);
    model.innerHTML = spModelOptions(catalog, choice.type, choice.vendor, choice.profile);
    formEl.querySelector('.sp-preview').innerHTML = spPreview(catalog, choice);
  }
  let note = formEl.querySelector('.sl-note');
  if (!note) {
    note = document.createElement('p');
    note.className = 'sl-note field-note';
    note.setAttribute('role', 'status');
    formEl.querySelector('.sp-preview')?.after(note);
  }
  note.textContent = slNote(catalog);
  spSync(formEl);
}

async function slRefresh() {
  let fresh;
  try { fresh = await api('sims/library', {}); } catch (error) { fresh = {...spCatalog(), library: {state: 'failed', problem: error.message, count: 0}}; }
  if (state && typeof state === 'object') state.sim_catalog = fresh;
  const formEl = document.querySelector('#dialog[open] form[data-form="sim-add"]');
  if (!formEl) return;
  const catalog = spCatalog(fresh);
  slDraw(formEl, {...catalog, library: fresh.library}, slKeep(catalog, spChoice(formEl), spFollow));
}

if (typeof document !== 'undefined') {
  const install = () => {
    if (typeof spAddForm !== 'function' || typeof spPreview !== 'function' || typeof simSubmit !== 'function') return;
    const basePreview = spPreview, baseForm = simAddForm, baseSubmit = simSubmit;
    spPreview = (catalog, choice) => slPreview(catalog, choice, basePreview, typeof rcPicture === 'function' ? rcPicture : null, spPicture);
    simAddForm = () => {
      baseForm();
      const formEl = document.querySelector('#dialog form[data-form="sim-add"]');
      if (!formEl) return;
      const raw = (state && state.sim_catalog) || {};
      slDraw(formEl, {...spCatalog(raw), library: {...(raw.library || {}), state: raw.library && raw.library.state === 'signed_out' ? 'signed_out' : 'loading'}}, spChoice(formEl));
      slRefresh();
    };
    simSubmit = async (kind, p, f) => {
      const adding = baseSubmit(kind, p, f);
      // After the dialog of web/sim_profiles.js has said its own (shorter) wait: a library model is fetched first.
      if (kind === 'sim-add' && slIsLibrary(spCatalog(), p.profile_id)) toast(SL_WAIT);
      return adding;
    };
  };
  // After web/sim_profiles.js has put its own dialog in place (it does so on the same event, registered earlier).
  if (document.readyState === 'complete') install();
  else document.addEventListener('DOMContentLoaded', install);
}
