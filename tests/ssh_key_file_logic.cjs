// Pure-logic checks of web/ssh_key_file.js: a file the user picked is, or is not, a private key to log in with.
//   node tests/ssh_key_file_logic.cjs
const {readFileSync} = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');

const sandbox = {};
vm.createContext(sandbox);
vm.runInContext(readFileSync('web/ssh_key_file.js', 'utf8'), sandbox);
const check = (name, text, size) => JSON.parse(JSON.stringify(sandbox.sshKeyFileCheck(name, text, size)));
let checks = 0;
const accepted = (name, text) => {
  const result = check(name, text);
  assert.equal(result.ok, true, `${name} -> ${result.error}`);
  assert.equal(result.text.endsWith('\n'), true, name);
  checks += 1;
  return result;
};
const refused = (name, text, mention, size) => {
  const result = check(name, text, size);
  assert.equal(result.ok, false, name);
  assert.ok(result.error.includes(mention), `${name}: ${result.error}`);
  checks += 1;
};
// Made-up bodies: the check looks at the frame of the file, never at the key itself.
const body = 'b3BlbnNzaC1rZXktdjEAAAAABG5vbmU=\n';
const framed = kind => `-----BEGIN ${kind}-----\n${body}-----END ${kind}-----\n`;

accepted('id_ed25519', framed('OPENSSH PRIVATE KEY'));
accepted('id_rsa', framed('RSA PRIVATE KEY'));
accepted('id_ecdsa', framed('EC PRIVATE KEY'));
accepted('robot.pem', framed('PRIVATE KEY'));
accepted('locked.pem', framed('ENCRYPTED PRIVATE KEY'));
// Line ends of another system and a missing last line end are put right: the key text is what gets sent.
assert.equal(accepted('windows.pem', framed('OPENSSH PRIVATE KEY').replace(/\n/g, '\r\n')).text, framed('OPENSSH PRIVATE KEY'));
assert.equal(accepted('no-newline', framed('OPENSSH PRIVATE KEY').trimEnd()).text, framed('OPENSSH PRIVATE KEY'));
checks += 2;

refused('id_ed25519.pub', 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5 someone@host\n', '公钥');
refused('renamed', 'ecdsa-sha2-nistp256 AAAAE2VjZHNh someone@host\n', '公钥');
refused('public.pem', framed('PUBLIC KEY'), '公钥');
refused('id_rsa.pub', framed('OPENSSH PRIVATE KEY'), '.pub');          // the name says public: ask, do not guess
refused('key.ppk', 'PuTTY-User-Key-File-3: ssh-ed25519\nEncryption: none\n', 'PuTTY');
refused('empty', '', '空');
refused('blank', ' \n\n', '空');
refused('notes.txt', 'the key is in the safe\n', '不像');
refused('known_hosts', '192.0.2.7 ssh-ed25519 AAAAC3NzaC1lZDI1NTE5\n', '不像');
refused('huge', framed('OPENSSH PRIVATE KEY'), '太大', 65537);

console.log(`${checks} ssh key file checks passed`);
