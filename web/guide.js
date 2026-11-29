'use strict';
// Issue #94 — 使用说明: one page that explains every page of the sidebar, chapter by chapter, and
// is where the open platform's documents are reached from.
//
//   * The chapters about the pages are data (web/guide_content.js): plain text, drawn here.
//   * The chapter 「开放平台」 is the interface document for third parties. Its lists of scopes, kinds
//     and interfaces come from web/open_platform_api.js, which a test keeps equal to what the cloud serves.
//   * 「使用指南」 of the account menu opens this page (it used to open a dialog written for an older product).
//
// The chapter list is a column of buttons, not links: an href="#x" here would be read as a page.

const GUIDE_ROUTE = 'guide';
const GUIDE_NAME = '使用说明';
const GUIDE_API_ID = 'open-platform';
const GUIDE_KEPT = 'nx-guide-chapter';
let guideChapter = '';

function guideChapters() {
  const pages = typeof GUIDE_CHAPTERS === 'undefined' ? [] : GUIDE_CHAPTERS;
  return [...pages, {id: GUIDE_API_ID, title: '开放平台', route: 'open-platform', api: true,
    intro: '让第三方程序经云平台使用你账号里的东西：查看机器人、技能、资料和记录，让机器人运行技能。这一章是给第三方开发者的接口文档。'}];
}

function guideCurrent() {
  const chapters = guideChapters();
  if (!guideChapter) { try { guideChapter = sessionStorage.getItem(GUIDE_KEPT) || ''; } catch { /* storage is off: start at the first chapter */ } }
  return chapters.find(c => c.id === guideChapter) || chapters[0];
}

// ---------------------------------------------------------------- an ordinary chapter
function guideSection(section) {
  const text = (section.text || []).map(p => `<p>${h(p)}</p>`).join('');
  const steps = (section.steps || []).length ? `<ol class="gd-steps">${section.steps.map(s => `<li>${h(s)}</li>`).join('')}</ol>` : '';
  const tips = (section.tips || []).length ? `<ul class="gd-tips">${section.tips.map(s => `<li>${h(s)}</li>`).join('')}</ul>` : '';
  return `<section class="gd-section"><h3>${h(section.title)}</h3>${text}${steps}${tips}</section>`;
}

// ---------------------------------------------------------------- the open platform chapter
const guideCode = text => `<pre class="nx-raw gd-code" data-keep-code>${h(text)}</pre>`;
const guideMethod = e => `<span class="gd-method${e.write ? ' write' : ''}">${h(e.method)}</span>`;

function guideApiBase() {
  const base = typeof opData !== 'undefined' && opData?.account?.api_base;
  return base || 'https://你的云平台地址' + OPEN_API.prefix;
}

function guideApiEndpoints() {
  const groups = [];
  for (const entry of OPEN_API.endpoints) {
    let group = groups.find(g => g.name === entry.group);
    if (!group) groups.push(group = {name: entry.group, entries: []});
    group.entries.push(entry);
  }
  return groups.map(g => `<h4>${h(g.name)}</h4><div class="table-wrap gd-table"><table><thead><tr><th>方法</th><th>地址</th><th>做什么</th><th>需要的权限</th></tr></thead><tbody>${
    g.entries.map(e => `<tr><td>${guideMethod(e)}</td><td><code data-keep-code>${h(e.path)}</code></td><td>${h(e.title)}</td><td>${e.scope ? `<code data-keep-code>${h(e.scope)}</code>` : '不需要 Key'}</td></tr>`).join('')
  }</tbody></table></div>`).join('');
}

function guideApi() {
  const base = guideApiBase(), open = base + '/open';
  const errors = [['401', 'unauthorized', '没带 Key，或 Key 已停用'], ['403', 'scope_missing', 'Key 没有这个接口需要的权限'],
    ['403', 'api_key_required', '用了登录会话：开放平台只接受 API Key'], ['403', 'remote_not_allowed', '机器人的主人没有对这个技能打开「允许远程调用」'],
    ['404', 'device_not_found / skill_not_found / workspace_record_not_found', '没有这个对象，或它不属于这个账号'],
    ['409', 'device_offline / estop_latched / call_in_progress', '机器人离线、急停锁存中，或正在执行另一个调用'],
    ['429', 'rate_limited', '太频繁；按返回的 retry_after 秒数等待后再试']];
  return `
  <section class="gd-section"><h3>三步接入</h3><ol class="gd-steps">
    <li>在「云平台账户」登录。开放平台由云平台提供，API Key 属于你的云平台账户。</li>
    <li>在「开放平台」点「新建 API Key」，选它可以做什么，把生成的 Key 交给第三方。Key 只显示一次。</li>
    <li>第三方程序在每个请求里带上这个 Key，访问下面的接口地址。</li></ol>
    <div class="button-row">${button('去开放平台', 'go-open-platform', 'small')}</div></section>
  <section class="gd-section"><h3>地址和身份</h3>
    <p>所有接口都在这个地址下面，返回 JSON：</p>${guideCode(open)}
    <p>只有目录不需要 Key。下面这条命令列出全部接口、权限范围和共享记录的种类：</p>
    ${guideCode(`curl ${open}`)}
    <p>其余的请求都用 HTTP 头带上 Key：</p>${guideCode(`curl -H "Authorization: Bearer nx_live_你的Key" \\\n     ${open}/robots`)}
    <p>一把 Key 只能看到、用到创建它的那个账号（组织）里的东西。</p></section>
  <section class="gd-section"><h3>权限范围</h3>
    <p>新建 Key 时选的「可以做什么」对应下面的权限范围。会改变东西的权限单独标出。</p>
    <div class="table-wrap gd-table"><table><thead><tr><th>权限范围</th><th>可以做什么</th><th></th></tr></thead><tbody>${
      OPEN_API.scopes.map(s => `<tr><td><code data-keep-code>${h(s.scope)}</code></td><td>${h(s.allows)}</td><td>${s.write ? '<span class="gd-method write">会改变</span>' : '<span class="gd-method">只读</span>'}</td></tr>`).join('')
    }</tbody></table></div></section>
  <section class="gd-section"><h3>全部接口</h3><p>地址里的 {…} 换成实际的编号。</p>${guideApiEndpoints()}</section>
  <section class="gd-section"><h3>让机器人运行技能</h3>
    <p>机器人要先连到云端，主人要在「我的机器人」里对这个技能打开「允许远程调用」。然后：</p>
    <ol class="gd-steps"><li>找到机器人和它的编号（device_id）。</li><li>看它装着哪些技能、各要什么参数。</li><li>发起调用。request_id 由你起，同一个 request_id 重发不会让机器人再做一遍。</li><li>查这次调用，直到状态是 succeeded、failed、cancelled、stopped、rejected、expired 或 lost。</li></ol>
    ${guideCode(`curl -H "Authorization: Bearer $KEY" ${open}/robots\ncurl -H "Authorization: Bearer $KEY" ${open}/robots/dlk_…/skills\ncurl -X POST -H "Authorization: Bearer $KEY" -H "Content-Type: application/json" \\\n     -d '{"request_id": "order-1001", "parameters": {"place": "会议室"}}' \\\n     ${open}/robots/dlk_…/skills/goto_place/calls\ncurl -H "Authorization: Bearer $KEY" ${open}/calls/cal_…`)}
    <ul class="gd-tips"><li>一台机器人同一时间只执行一个远程调用。</li><li>取消：POST /open/calls/{call_id}/cancel。请求停止：POST /open/robots/{device_id}/stop，机器人下一次同步时停止并锁存。</li>
      <li>经网络的停止是尽力而为，不能代替现场的急停。让真机运动前，现场要有人看着。</li></ul></section>
  <section class="gd-section"><h3>应用共享的记录</h3>
    <p>任务、应用、运行记录等保存在主人的电脑上。主人在「开放平台」打开共享后，它们的摘要同步到云平台，第三方才能查看；主人停止共享时这些记录会被删除。共享的种类：</p>
    <div class="table-wrap gd-table"><table><thead><tr><th>种类（kind）</th><th>一条记录是什么</th></tr></thead><tbody>${
      OPEN_API.kinds.map(k => `<tr><td><code data-keep-code>${h(k.kind)}</code></td><td>${h(k.title)}</td></tr>`).join('')
    }</tbody></table></div>
    ${guideCode(`curl -H "Authorization: Bearer $KEY" "${open}/workspace/runs?task_id=project-…&limit=20"`)}
    <p>每条记录有 id、kind、title、status、task_id、updated_at、synced_at 和 data。data 里是这类记录的摘要，不含地址、密码、密钥、参数取值和日志。</p></section>
  <section class="gd-section"><h3>翻页、次数和出错</h3>
    <ul class="gd-tips"><li>列表新的在前。limit 是每页条数；返回的 more 为 true 时，把 next_before 作为 before 再请求，就是下一页。资料库的列表用 limit 和 offset。</li>
      <li>每把 Key 每分钟最多读 600 次、发起 60 次调用。</li><li>出错时返回 {"error": "给人看的说明", "code": "给程序判断的代码"}。常见的：</li></ul>
    <div class="table-wrap gd-table"><table><thead><tr><th>状态码</th><th>code</th><th>意思</th></tr></thead><tbody>${
      errors.map(([status, code, meaning]) => `<tr><td>${status}</td><td><code data-keep-code>${h(code)}</code></td><td>${h(meaning)}</td></tr>`).join('')
    }</tbody></table></div></section>
  <section class="gd-section"><h3>保管好 Key</h3><ul class="gd-tips"><li>Key 等同于授权，不要写进网页前端或公开的代码仓库。</li>
    <li>给每个第三方单独建一把，只给它需要的权限；不用了，或怀疑泄露了，就在「开放平台」停用。</li></ul></section>`;
}

// ---------------------------------------------------------------- the page
function guideView() {
  const chapters = guideChapters(), chapter = chapters.find(c => c.id === guideCurrent().id), index = chapters.indexOf(chapter);
  const number = n => String(n + 1).padStart(2, '0');
  const toc = chapters.map((c, i) => `<button type="button" class="gd-toc-item${c === chapter ? ' current' : ''}${c.api ? ' api' : ''}" data-action="guide-go" data-id="${h(c.id)}" ${c === chapter ? 'aria-current="true"' : ''}><i>${number(i)}</i>${h(c.title)}</button>`).join('');
  const body = chapter.api ? guideApi() : (chapter.sections || []).map(guideSection).join('');
  const open = chapter.route && !chapter.api && views[chapter.route] ? button('打开「' + h(chapter.title) + '」', 'go-' + chapter.route, 'secondary small') : '';
  const prev = chapters[index - 1], next = chapters[index + 1];
  return heading('USER GUIDE', GUIDE_NAME, '', button('开放平台接口文档', 'guide-go', 'secondary', GUIDE_API_ID)) +
    `<div class="gd"><div class="gd-toc" role="group" aria-label="章节">${toc}</div>
      <article class="gd-chapter" data-guide-chapter="${h(chapter.id)}">
        <header class="gd-head"><span class="gd-number">${number(index)}</span><div><h2>${h(chapter.title)}</h2><p class="gd-intro">${h(chapter.intro || '')}</p>${open ? `<div class="button-row">${open}</div>` : ''}</div></header>
        ${body}
        <footer class="gd-foot">${prev ? `<button type="button" class="gd-turn" data-action="guide-go" data-id="${h(prev.id)}"><span>上一章</span>${h(prev.title)}</button>` : '<span></span>'}
          ${next ? `<button type="button" class="gd-turn next" data-action="guide-go" data-id="${h(next.id)}"><span>下一章</span>${h(next.title)}</button>` : ''}</footer>
      </article></div>`;
}

function guideOpen(id) {
  if (id && guideChapters().some(c => c.id === id)) {
    guideChapter = id;
    try { sessionStorage.setItem(GUIDE_KEPT, id); } catch { /* storage is off: the chapter is kept until the page is reloaded */ }
  }
  if ($('#dialog').open) $('#dialog').close();
  if (location.hash.slice(1) !== GUIDE_ROUTE) { location.hash = GUIDE_ROUTE; return; }     // the address, not `current`: a page change may still be on its way
  if (current !== GUIDE_ROUTE) return;
  render();
  $('#content-scroll').scrollTo(0, 0);
}

function guideInstall() {
  navigation.push([GUIDE_ROUTE, GUIDE_NAME]);
  views[GUIDE_ROUTE] = guideView;
  const baseAction = action;
  action = async (type, id, el) => {
    if (type === 'guide-go') return guideOpen(id);
    if (type === 'guide' || type === 'system-info') return guideOpen('');
    return baseAction(type, id, el);
  };
  if (location.hash.slice(1) === GUIDE_ROUTE) route();      // app.js routed before this file was loaded
}

if (typeof views === 'object' && typeof render === 'function') guideInstall();
