// Pure-logic checks of web/usage_billing.js (issue #93): 用量与账单 is drawn from what the sessions
// really used — the Tokens and their split, who charges, per model, per session — and no longer
// from the credit ledger nobody writes to.
//   node tests/usage_billing_logic.cjs        (from the repository root)
const {readFileSync} = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');

const escapes = {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'};
const h = v => String(v ?? '').replace(/[&<>"']/g, c => escapes[c]);
const button = (text, action, cls = '', id = '') => `<button type="button" class="button ${cls}" data-action="${action}" ${id ? `data-id="${h(id)}"` : ''}>${text}</button>`;
const badge = (text, cls = '') => `<span class="status ${cls}"><i class="dot"></i>${h(text)}</span>`;
const table = (headers, data) => `<div class="table-wrap"><table><thead><tr>${headers.map(x => `<th>${x}</th>`).join('')}</tr></thead><tbody>${data.join('')}</tbody></table></div>`;
const empty = (title, sub, b = '') => `<div class="empty"><b>${title}</b>${sub}${b ? `<div>${b}</div>` : ''}</div>`;
const heading = (en, title, sub, buttons = '') => `<div class="page-head"><div><div class="eyebrow">${en}</div><h1>${title}</h1></div><div class="button-row">${buttons}</div></div>`;
const sandbox = {h, button, badge, table, empty, heading, date: v => (v ? String(v).slice(5, 16).replace('T', ' ') : '—')};
vm.createContext(sandbox);
const page = vm.runInContext(readFileSync('web/usage_billing.js', 'utf8') +
  '\n;({ubNumber, ubShare, ubSplit, ubMoney, ubTotal, ubAccount, ubModels, ubRow, ubRecords, ubBody, ubView, UB_STATUS})', sandbox);

let checks = 0;
const ok = (condition, what) => { assert.ok(condition, what); checks += 1; };
const same = (actual, expected, what) => { assert.deepEqual(JSON.parse(JSON.stringify(actual ?? null)), expected, what); checks += 1; };
const text = html => html.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim();

const usage = {tokens: 31192, input: 30940, cached: 3200, output: 252, reasoning: 0, sessions: 1};
const record = {id: 'agent-session-a', at: '2026-11-28T02:40:16+00:00', name: '搭一个上楼的场景', mode: 'engineering', mode_name: '工程任务',
                model: 'gpt-x', billing: 'tokenfans', source: 'TokenFans', status: 'interrupted', task: '上楼任务',
                tokens: 31192, input: 30940, cached: 3200, output: 252, reasoning: 0};
const account = {name: 'TokenFans', connected: true, balance: null, balance_at: null, console_url: 'https://tokenfans.ai'};
const bill = {usage, models: [{model: 'gpt-x', billing: 'tokenfans', source: 'TokenFans', sessions: 1, tokens: 31192}],
              sources: [{billing: 'tokenfans', source: 'TokenFans', sessions: 1, tokens: 31192}], records: [record], records_total: 1, account};
const none = {usage: {tokens: 0, input: 0, cached: 0, output: 0, reasoning: 0, sessions: 0}, models: [], sources: [], records: [], records_total: 0,
              account: {name: 'TokenFans', connected: false, balance: null, balance_at: null, console_url: null}};

// ---- numbers
same(page.ubNumber(31192), '31,192', 'thousands are grouped');
same(page.ubNumber(0), '0');
same(page.ubNumber(undefined), '0', 'a missing figure is 0, not NaN');
same(page.ubShare(3200, 31192), '10%');
same(page.ubShare(252, 31192), '0.8%', 'a small share keeps a decimal');
same(page.ubShare(0, 31192), '0%');
same(page.ubShare(5, 0), '', 'no whole, no share');
same(page.ubShare(9, 3), '100%', 'never above the whole');

// ---- the split of the Tokens
same(page.ubSplit(usage).map(p => [p.key, p.tokens, p.share]), [['fresh', 27740, '89%'], ['cached', 3200, '10%'], ['output', 252, '0.8%']],
  'input is split into what was cached and what was not; the three add up to the total');
same(page.ubSplit(usage).reduce((sum, p) => sum + p.tokens, 0), usage.tokens);
same(page.ubSplit({...usage, cached: 0}).map(p => p.key), ['fresh', 'output'], 'a part of 0 is not drawn');
same(page.ubSplit({tokens: 10, input: 4, cached: 9, output: 6}).map(p => [p.key, p.tokens]), [['cached', 4], ['output', 6]], 'cached is never more than the input');
same(page.ubSplit(none.usage), [], 'nothing used, nothing to split');
same(page.ubSplit({tokens: 100, input: 60, cached: 10, output: 30}).map(p => [p.key, p.tokens, p.share]),
  [['fresh', 50, '50%'], ['cached', 10, '10%'], ['output', 30, '30%'], ['other', 10, '10%']], 'a total the parts do not explain is shown as 其他, so the legend adds up to the figure');

// ---- money is said only as TokenFans gave it
same(page.ubMoney({minor: 12345, currency: 'CNY'}), '¥ 123.45');
same(page.ubMoney({minor: 500, currency: 'USD'}), 'USD 5.00');
same(page.ubMoney(null), '');

// ---- the big figure
const total = page.ubTotal(bill);
ok(/class="ub-figure">31,192</.test(total), 'the Tokens really used are the figure of the page');
ok(text(total).includes('来自 1 次用过模型的会话'));
ok(total.includes('ub-part ub-fresh') && total.includes('ub-part ub-cached') && total.includes('ub-part ub-output'));
ok(/aria-label="输入 89%，缓存输入 10%，输出 0.8%"/.test(total), 'the bar is described in words');
ok(!page.ubTotal(none).includes('ub-bar') && text(page.ubTotal(none)).includes('还没有会话用过模型'), 'no bar without usage');

// ---- who charges
const unknown = page.ubAccount(bill);
ok(text(unknown).includes('计费方 · TokenFans') && text(unknown).includes('余额未知'), 'a key connection has no balance: said so, no number invented');
ok(unknown.includes('data-action="go-cloud"'));
const known = page.ubAccount({...bill, account: {...account, balance: {minor: 12345, currency: 'CNY'}, balance_at: '2026-11-27T09:11:42+00:00'}});
ok(text(known).includes('¥ 123.45') && text(known).includes('11-27 09:11') && !known.includes('data-action'), 'the balance with when TokenFans said it');
const off = page.ubAccount(none);
ok(text(off).includes('未连接') && off.includes('去连接 TokenFans'));
const mixed = page.ubAccount({...bill, sources: [...bill.sources, {billing: 'cloud', source: '云平台', sessions: 2, tokens: 3500}]});
ok(text(mixed).includes('另有 云平台 3,500 Tokens，由对方计费'), 'what somebody else charges is named');
ok(!unknown.includes('另有'));
for (const html of [unknown, known, off]) ok(!/额度点|申请平台额度|非货币金额/.test(html), 'the unused credit ledger is gone');

// ---- per model
const models = page.ubModels({...bill, usage: {...usage, tokens: 40000}, models: [
  {model: 'gpt-x', billing: 'tokenfans', source: 'TokenFans', sessions: 3, tokens: 30000},
  {model: '', billing: 'provider', source: '自有模型的供应商', sessions: 1, tokens: 10000}]});
ok(/<th>模型<\/th><th>计费方<\/th><th>会话数<\/th><th>Tokens<\/th><th>占比<\/th>/.test(models));
ok(text(models).includes('gpt-x TokenFans 3 30,000 75%') && text(models).includes('未记录模型 自有模型的供应商 1 10,000 25%'));
ok(models.includes('style="width:75.00%"'));
same(page.ubModels(none), '', 'no table of models without usage');

// ---- per session
const row = page.ubRow(record);
ok(row.includes('data-ub-record="agent-session-a"'));
same(text(row), '11-28 02:40 搭一个上楼的场景 工程任务 · 上楼任务 gpt-x 30,940 252 31,192 TokenFans 已中断');
ok(text(page.ubRow({...record, name: '', task: '', status: 'new-state'})).includes('工程任务 工程任务 gpt-x') , 'a session without a name is called by what it was for');
ok(text(page.ubRow({...record, status: 'new-state'})).endsWith('new-state'), 'an unknown state is shown as it is');
ok(page.ubRow({...record, name: '<img src=x onerror=1>'}).includes('&lt;img'), 'names are escaped');
ok(text(page.ubRow({...record, status: 'constructor'})).endsWith('constructor'), 'a state named like a built-in does not break the row');
const records = page.ubRecords(bill);
ok(/<th>时间<\/th><th>用在哪里<\/th><th>模型<\/th><th>输入<\/th><th>输出<\/th><th>合计 Tokens<\/th><th>计费方<\/th><th>状态<\/th>/.test(records));
ok(text(records).includes('用量明细 1 条'));
ok(text(page.ubRecords({...bill, records_total: 420})).includes('最近 1 条，共 420 条'), 'a cut list says so');
const blank = page.ubRecords(none);
ok(blank.includes('class="empty"') && blank.includes('data-action="go-robots"'), 'the empty list offers a next step (ux02)');

// ---- the page
const body = page.ubBody(bill, '');
ok(body.indexOf('ub-total') < body.indexOf('ub-account') && body.indexOf('ub-account') < body.indexOf('按模型') && body.indexOf('按模型') < body.indexOf('用量明细'));
ok(page.ubBody(null, '').includes('aria-busy="true"') && text(page.ubBody(null, '')).includes('正在读取用量'));
const failed = page.ubBody(null, '网络 <断了>');
ok(failed.includes('网络 &lt;断了&gt;') && failed.includes('data-action="ub-refresh"'), 'a failed read says why and offers to read again');
const stale = page.ubBody(bill, '网络断了', '10:42');
ok(text(stale).includes('刚才没读到最新用量，下面是 10:42 读到的') && stale.includes('class="ub-figure">31,192<'), 'a failed re-read keeps the last figures and says how old they are');
ok(!body.includes('ub-stale'));
const view = page.ubView();
ok(view.includes('<h1>用量与账单</h1>') && view.includes('data-action="ub-refresh"') && view.includes('data-ub'));
ok(!/申请平台额度|用量账本|额度申请|notice/.test(view + body), 'no credit request, no ledger, no notice box');

console.log(`usage_billing_logic: ${checks} checks passed`);
