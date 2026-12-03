// Private-key login: pick the key file instead of pasting its text (asked for on 2026-12-03, issue #101).
// Every private-key box of the connection forms (the device, each jump host, the edit form) gets a
// "选择密钥文件" button. The file is read in this page and its text put into the box: from there on it is
// the same as a pasted key, and nothing is sent before the form is.

const SSH_KEY_FILE_LIMIT = 65536;      // bytes; a private key is a few kilobytes
const SSH_KEY_FILE_PUBLIC = /^(?:ssh-(?:rsa|dss|ed25519)|ecdsa-sha2-\S+|sk-\S+)\s/;
const SSH_KEY_FILE_FRAME = /-----BEGIN ([A-Z0-9 ]*)PRIVATE KEY-----[\s\S]+-----END \1PRIVATE KEY-----/;

// Whether the picked file can be used as a private key: {ok, text} or {ok: false, error}.
// Only the frame of the file is looked at; whether the host accepts the key shows at login.
function sshKeyFileCheck(name, text, size) {
  const refuse = error => ({ok: false, error});
  if ((size ?? String(text).length) > SSH_KEY_FILE_LIMIT) return refuse('这个文件太大，不像私钥文件（私钥只有几 KB）。');
  const clean = String(text ?? '').replace(/\r\n?/g, '\n').trim();
  if (!clean) return refuse('这个文件是空的。');
  if (SSH_KEY_FILE_PUBLIC.test(clean) || /-----BEGIN [A-Z0-9 ]*PUBLIC KEY-----/.test(clean)) {
    return refuse('这是公钥。登录要用私钥：同一个文件夹里不带 .pub 的那个文件，例如 id_ed25519。');
  }
  if (/\.pub$/i.test(String(name ?? ''))) return refuse('文件名以 .pub 结尾的是公钥。登录要用私钥：同一个文件夹里不带 .pub 的那个文件。');
  if (/^PuTTY-User-Key-File/.test(clean)) return refuse('这是 PuTTY 格式的密钥（.ppk）。请先在 PuTTYgen 里导出为 OpenSSH 格式，再选导出的文件。');
  if (!SSH_KEY_FILE_FRAME.test(clean)) return refuse('这个文件不像私钥：私钥以“-----BEGIN … PRIVATE KEY-----”开头。');
  return {ok: true, text: clean + '\n'};
}

function sshKeyFileSay(box, text, bad) {
  const status = box.querySelector('[data-key-file-status]');
  status.textContent = text;
  status.classList.toggle('bad', Boolean(bad));
}

async function sshKeyFilePicked(input) {
  const box = input.closest('.ssh-key-file'), area = box.parentNode.querySelector('textarea'), file = input.files[0];
  input.value = '';                                    // the same file can be picked again after it was changed
  if (!file || !area) return;
  let checked;
  try {
    checked = file.size > SSH_KEY_FILE_LIMIT ? sshKeyFileCheck(file.name, '', file.size) : sshKeyFileCheck(file.name, await file.text(), file.size);
  } catch (error) {
    checked = {ok: false, error: '读不了这个文件；请确认它还在，并且当前用户可以读取。'};
  }
  if (!checked.ok) return sshKeyFileSay(box, checked.error, true);
  area.value = checked.text;
  area.dispatchEvent(new Event('input', {bubbles: true}));
  area.dispatchEvent(new Event('change', {bubbles: true}));
  sshKeyFileSay(box, `已填入 ${file.name} 的内容。带口令的私钥请在下面填写解密口令。`);
}

// Add the button under every private-key box that has none yet.
function sshKeyFileDecorate(root) {
  for (const area of root.querySelectorAll('textarea[name$="private_key"]:not([data-key-file])')) {
    area.dataset.keyFile = '1';
    const box = document.createElement('span');
    box.className = 'ssh-key-file';
    box.innerHTML = '<button type="button" class="button secondary small" data-key-file-pick>选择密钥文件</button>' +
      '<input type="file" data-key-file-input hidden aria-label="私钥文件">' +
      '<small data-key-file-status role="status" aria-live="polite">可以粘贴，也可以选本机的私钥文件，例如 ~/.ssh/id_ed25519' +
      '（在选择文件的窗口里按 ⌘⇧. 显示隐藏的 .ssh 文件夹）。</small>';
    area.after(box);
  }
}

if (typeof document === 'object' && document.addEventListener) {
  document.addEventListener('click', event => {
    const pick = event.target.closest && event.target.closest('[data-key-file-pick]');
    if (!pick) return;
    event.preventDefault();                            // the button sits inside the field's label
    pick.parentNode.querySelector('[data-key-file-input]').click();
  });
  document.addEventListener('change', event => {
    if (event.target.matches && event.target.matches('[data-key-file-input]')) sshKeyFilePicked(event.target);
  });
  const start = () => {
    sshKeyFileDecorate(document);
    new MutationObserver(() => sshKeyFileDecorate(document)).observe(document.body, {childList: true, subtree: true});
  };
  if (document.body) start(); else document.addEventListener('DOMContentLoaded', start);
}
