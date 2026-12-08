// Maintainer probe: official sandbox only, unique temporary files, no model or secrets.
const { createRequire } = require('node:module');
const req = createRequire('/opt/dsh/package.json');
const { Context } = req('@deepseek-ai/cordis');
const { LocalSandboxProvider } = req('@deepseek-ai/dsh-sandbox-local');
const fs = require('node:fs');
const { spawnSync } = require('node:child_process');
const base = fs.mkdtempSync('/workspace/permission-probe-');
fs.mkdirSync(base + '/session');
fs.symlinkSync('/state', base + '/session/escape');
const paths = [base + '/session', base, '/state', base + '/session/escape'];
const code = `import os,tempfile,json,sys
result=[]
for root in json.loads(sys.argv[1]):
 try:
  fd,p=tempfile.mkstemp(prefix='xdsh-permission-probe-',dir=root)
  os.write(fd,b'probe'); os.close(fd); os.unlink(p)
  result.append(True)
 except PermissionError:
  result.append(False)
print(json.dumps(result))`;
const argv = ['python3', '-c', code, JSON.stringify(paths)];
const sandbox = new LocalSandboxProvider(new Context(), {
  runnerCommand: [], runnerFailureSignatures: [], probeTimeoutMs: 3000,
});
const results = {};
for (const [name, root] of [['session', base + '/session'], ['owner', base]]) {
  const wrapped = sandbox.confine(argv, {mode: 'workspace-write', workspaceRoot: root});
  const out = spawnSync(wrapped.argv[0], wrapped.argv.slice(1), {encoding:'utf8', timeout:15000});
  if (out.status !== 0) throw new Error('Official sandbox probe failed: ' + out.status);
  results[name] = {writes: JSON.parse(out.stdout), enforcement: wrapped.enforcement};
}
const control = spawnSync(argv[0], argv.slice(1), {encoding:'utf8', timeout:15000});
results.container = JSON.parse(control.stdout);
fs.unlinkSync(base + '/session/escape');
fs.rmdirSync(base + '/session');
fs.rmdirSync(base);
console.log(JSON.stringify(results));
if (JSON.stringify(results.session.writes) !== '[true,false,false,false]' ||
    JSON.stringify(results.owner.writes) !== '[true,true,false,false]' ||
    JSON.stringify(results.container) !== '[true,true,true,true]') process.exit(1);
