// Maintainer probe: actual RC2 services, no LLM, credentials or user session.
// Run in an isolated container, or pass XDSH_EXEC_PROBE_ROOT=/state/<probe-root>.
const {createRequire} = require('node:module');
const requireDsh = createRequire('/opt/dsh/package.json');
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const {Context} = requireDsh('@deepseek-ai/cordis');
const {LocalSubprocessRuntime} = requireDsh('@deepseek-ai/dsh-subprocess-local');
const {LocalSandboxProvider} = requireDsh('@deepseek-ai/dsh-sandbox-local');
const {SandboxPolicyService} = requireDsh('@deepseek-ai/dsh-sandbox-policy');
const {SandboxBashExecutor} = requireDsh('@deepseek-ai/dsh-bash-sandbox');
const {SandboxedFileSystem} = requireDsh('@deepseek-ai/dsh-fs-sandbox');
const {runRipgrep} = requireDsh('@deepseek-ai/dsh-tool-fs-search');
let phase = 'composition';

async function main() {
  const parent = process.env.XDSH_EXEC_PROBE_ROOT || '/workspace';
  const root = fs.mkdtempSync(path.join(parent, 'xdsh-execution-probe-'));
  const file = path.join(root, 'probe.txt');
  const outside = path.join(parent, path.basename(root) + '-outside.txt');
  const ctx = new Context();
  const fibers = [];
  const checks = {};
  try {
    fibers.push(await ctx.plugin(LocalSubprocessRuntime));
    fibers.push(await ctx.plugin(LocalSandboxProvider, {
      runnerCommand: [], runnerFailureSignatures: [], probeTimeoutMs: 3000,
    }));
    fibers.push(await ctx.plugin(SandboxPolicyService,
      {mode: 'workspace-write', workspaceRoot: root}));
    fibers.push(await ctx.plugin(SandboxBashExecutor, {cwd: root, timeoutMs: 10000}));
    fibers.push(await ctx.plugin(SandboxedFileSystem, {cwd: root}));
    phase = 'native-file';
    const target = await ctx.fs.resolve(file);
    await ctx.fs.writeText(target, 'XDSH_EXECUTION_PROBE\n');
    assert.equal(await ctx.fs.readText(target), 'XDSH_EXECUTION_PROBE\n');
    checks.native_file_write_read = true;

    phase = 'sandboxed-bash';
    const result = await ctx.shell.run(ctx.shell.resolve({
      command: 'python3 -c "print(2 + 3)"', workdir: root,
    }));
    assert.equal(result.exitCode, 0);
    assert.equal(result.stdout.text.trim(), '5');
    assert.equal(result.sandbox.mode, 'workspace-write');
    assert.equal(result.sandbox.denied, false);
    checks.sandboxed_bash_python = true;
    checks.sandbox_enforcement = result.sandbox.enforcement;

    const exec = {agent: {session: {header: {cwd: root}}},
      signal: AbortSignal.timeout(10000)};
    phase = 'glob';
    const glob = await runRipgrep(ctx, exec, 'glob',
      ['--files', '--glob', '*.txt', '.'], 65536, 100, 4096);
    assert.ok(glob.stdout.includes('probe.txt'));
    checks.glob_subprocess = true;
    phase = 'grep';
    const grep = await runRipgrep(ctx, exec, 'grep',
      ['--json', 'XDSH_EXECUTION_PROBE', '.'], 65536, 100, 4096);
    assert.ok(grep.stdout.includes('XDSH_EXECUTION_PROBE'));
    checks.grep_subprocess = true;
    phase = 'workspace-boundary';
    await assert.rejects(
      () => ctx.fs.resolve(outside).then(target => ctx.fs.writeText(target, 'must-not-write')),
      error => error.code === 'FS_SANDBOX_DENIED',
    );
    const code = `from pathlib import Path; Path(${JSON.stringify(outside)}).write_text('denied')`;
    const quoted = "'" + code.replace(/'/g, "'\\''") + "'";
    const denied = await ctx.shell.run(ctx.shell.resolve({
      command: 'python3 -c ' + quoted, workdir: root,
    }));
    assert.notEqual(denied.exitCode, 0);
    assert.equal(fs.existsSync(outside), false);
    checks.outside_workspace_write_denied = true;
    console.log(JSON.stringify({passed: true, checks}));
  } finally {
    for (const fiber of fibers.reverse()) await fiber.dispose();
    if (fs.existsSync(file)) fs.unlinkSync(file);
    if (fs.existsSync(outside)) fs.unlinkSync(outside);
    fs.rmdirSync(root);
  }
}

main().catch((error) => {
  console.log(JSON.stringify({passed: false, phase, error: error.code || error.name}));
  process.exitCode = 1;
});
