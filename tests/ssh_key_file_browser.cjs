// Browser acceptance (issue #101, 2026-12-03): log in to a robot with a private key picked as a file.
// A public key picked by mistake is refused with a reason and leaves the box alone; the private key file
// fills the box; the robot then lets the console in with it and the hardware scan follows.
// Fixture: tests/ssh_key_file_browser_fixture.py (a local SSH protocol fixture and a key made up per run).
// BRAIN_BROWSER=webkit runs it on WebKit, the engine of the desktop app (WKWebView); default Chromium.
const engine = require(process.env.BRAIN_PLAYWRIGHT_MODULE || 'playwright')[process.env.BRAIN_BROWSER || 'chromium'];
const {gateSignIn} = require('./gate_helper.cjs');
const crypto = require('crypto');
const fs = require('fs');

(async () => {
  const cfg = JSON.parse(fs.readFileSync(process.argv[2] || process.env.BRAIN_QA_CONFIG || '/tmp/neuxmind-ssh-key-file-ui.json'));
  const shots = process.argv[3] || '';
  const browser = await engine.launch({executablePath: process.env.BRAIN_CHROMIUM_PATH});
  const page = await browser.newPage({viewport: {width: 1440, height: 1000}}), errors = [];
  require('./robots_page_helper.cjs').throughRobotsPage(page);
  page.on('pageerror', e => errors.push(e.message));
  const dialog = page.locator('#dialog');
  const fill = async (n, v) => page.locator(`#dialog [name="${n}"]`).fill(String(v));
  const submit = async () => {
    await page.locator('#dialog button[type=submit]').click();
    await page.waitForTimeout(150);
    const e = await page.locator('.form-error').allTextContents();
    if (e.some(Boolean)) throw Error(e.join(';'));
  };
  const check = (ok, what) => { if (!ok) throw Error(what); };

  await page.goto(cfg.url);
  await gateSignIn(page, {name: '密钥文件验收', email: 'keyfile@example.test', password: 'key1-' + crypto.randomBytes(8).toString('hex')});
  await page.locator('[data-action="journey-start"]').first().click();
  await fill('name', '用密钥文件接入'); await fill('objective', '选私钥文件登录机器人');
  await submit();

  await page.goto(cfg.url + '/#robots');
  await page.locator('[data-action="engine-ssh"]').first().click();
  await fill('name', '密钥登录的机器人'); await fill('host', '127.0.0.1'); await fill('port', cfg.target_port);
  await page.locator('#dialog [name=family]').selectOption('quadruped'); await require('./robot_model_helper.cjs').fillBrandAndModel(page);
  await fill('username', cfg.target_user);
  await page.locator('#dialog [name=auth]').selectOption('key');
  const area = page.locator('#dialog textarea[name=private_key]'), row = page.locator('#dialog #ssh-key .ssh-key-file');
  await row.getByRole('button', {name: '选择密钥文件'}).waitFor();
  const pick = files => row.locator('input[type=file]').setInputFiles(files);
  const status = row.locator('[data-key-file-status]');

  // 1. The public key by mistake: said so, box untouched.
  await pick({name: 'id_ecdsa.pub', mimeType: 'text/plain', buffer: Buffer.from(cfg.public_key + '\n')});
  await page.waitForFunction(() => document.querySelector('#dialog #ssh-key [data-key-file-status]').classList.contains('bad'));
  check((await status.innerText()).includes('公钥'), 'the public key was not named as one');
  check(await area.inputValue() === '', 'a refused file changed the box');
  await row.scrollIntoViewIfNeeded();
  if (shots) await dialog.screenshot({path: `${shots}/ssh-key-file-refused.png`});

  // 2. The private key file fills the box.
  await pick({name: 'id_ecdsa', mimeType: 'application/octet-stream', buffer: Buffer.from(cfg.private_key)});
  await page.waitForFunction(() => document.querySelector('#dialog textarea[name=private_key]').value.includes('PRIVATE KEY'));
  check(await area.inputValue() === cfg.private_key.trim() + '\n', 'the box does not hold the text of the file');
  check((await status.innerText()).includes('id_ecdsa') && !(await status.getAttribute('class') || '').includes('bad'), 'no word that the file was filled in');
  await row.scrollIntoViewIfNeeded();
  if (shots) await dialog.screenshot({path: `${shots}/ssh-key-file-filled.png`});

  // 3. The robot lets us in with it: fingerprint, then the hardware scan of a new connection.
  await submit();
  await dialog.getByText('确认 SSH 主机指纹', {exact: true}).waitFor();
  await page.locator('#dialog input[type=checkbox]').check();
  await submit();
  await dialog.getByText('硬件清单', {exact: true}).waitFor({timeout: 30000});

  // 4. The other key boxes have the button too: a jump host's.
  await page.reload();                                 // closes the scan dialog
  await page.locator('#navigation a').first().waitFor();
  await page.goto(cfg.url + '/#robots');
  await page.locator('[data-action="engine-ssh"]').first().click();
  await page.locator('#dialog [name=route]').selectOption('jump');
  const hopKeys = await page.locator('#dialog textarea[name$="private_key"]').count();
  const buttons = await page.locator('#dialog [data-key-file-pick]').count();
  check(hopKeys >= 2 && buttons === hopKeys, `key boxes ${hopKeys}, buttons ${buttons}`);

  await browser.close();
  console.log(JSON.stringify({passed: errors.length === 0, browser: process.env.BRAIN_BROWSER || 'chromium', publicKeyRefused: true, fileFillsTheBox: true, loggedInWithTheFile: true, everyKeyBoxHasTheButton: true, jsErrors: errors.length, errors}));
  process.exit(errors.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
