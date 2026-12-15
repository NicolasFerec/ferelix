import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { once } from 'node:events';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import { setTimeout as delay } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';

const launcher = fileURLToPath(new URL('./start.mjs', import.meta.url));
const options = { skip: process.platform !== 'linux', timeout: 12000 };

function launch(t, mode) {
    const dir = mkdtempSync(join(tmpdir(), 'ferelix-launcher-'));
    // Keep tests independent of running dev servers and never invoke real uv or pnpm.
    writeFileSync(join(dir, 'ports.mjs'), `
        import { Server } from 'node:net';
        const listen = Server.prototype.listen;
        Server.prototype.listen = function (_, ...args) { return listen.call(this, 0, ...args); };
    `);
    for (const command of ['uv', 'pnpm']) {
        writeFileSync(join(dir, command), `#!${process.execPath}
            const role = process.argv[3] === 'alembic' ? 'migration' : '${command}';
            require('node:fs').writeFileSync(__dirname + '/' + role + '.pid', String(process.pid));
            if (role === 'migration' && '${mode}' !== 'during-migration') {
                process.exit('${mode}' === 'failure' ? 2 : 0);
            }
            setInterval(() => {}, 1000);
        `, { mode: 0o700 });
    }
    const child = spawn(process.execPath, ['--import', join(dir, 'ports.mjs'), launcher, ...(mode === 'server-only' ? ['--server-only'] : [])], {
        env: { ...process.env, PATH: dir }, stdio: 'ignore',
    });
    const exited = once(child, 'exit');
    function pid(role) {
        try { return Number(readFileSync(join(dir, role + '.pid'), 'utf8')); }
        catch (error) { if (error.code !== 'ENOENT') throw error; }
    }
    t.after(() => {
        child.kill('SIGKILL');
        for (const role of ['uv', 'pnpm', 'migration']) {
            const id = pid(role);
            if (!id) continue;
            try {
                const args = readFileSync(`/proc/${id}/cmdline`, 'utf8').split('\0');
                if (args.includes(join(dir, role === 'pnpm' ? 'pnpm' : 'uv'))) process.kill(id, 'SIGKILL');
            } catch (error) {
                if (!['ENOENT', 'ESRCH'].includes(error.code)) throw error;
            }
        }
        rmSync(dir, { recursive: true, force: true });
    });
    return { child, exited, pid };
}

function running(id) {
    try { return readFileSync(`/proc/${id}/stat`, 'utf8').split(' ')[2] !== 'Z'; }
    catch (error) { if (error.code !== 'ENOENT') throw error; return false; }
}

async function until(condition, message) {
    for (let i = 0; i < 160; i++) {
        if (condition()) return;
        await delay(50);
    }
    assert.fail(message);
}

for (const signal of ['SIGKILL', 'SIGTERM']) {
    test(`stops both servers after launcher ${signal}`, options, async (t) => {
        const { child, exited, pid } = launch(t);
        await until(() => pid('uv') && pid('pnpm'), 'Servers did not start');
        child.kill(signal);
        const [code, reason] = await exited;
        if (signal === 'SIGTERM') assert.equal(code, 0);
        else assert.equal(reason, signal);
        await until(() => !running(pid('uv')) && !running(pid('pnpm')), 'Orphan server');
    });
}

test('launcher death during migration never starts servers', options, async (t) => {
    const { child, pid } = launch(t, 'during-migration');
    await until(() => pid('migration'), 'Migration did not start');
    child.kill('SIGKILL');
    await until(() => !running(pid('migration')), 'Orphan migration');
    assert.equal(pid('uv'), undefined);
    assert.equal(pid('pnpm'), undefined);
});

test('migration failure propagates and prevents startup', options, async (t) => {
    const { exited, pid } = launch(t, 'failure');
    assert.equal((await exited)[0], 1);
    assert.ok(pid('migration'));
    assert.equal(pid('uv'), undefined);
    assert.equal(pid('pnpm'), undefined);
});

test('backend failure shuts down the remaining frontend', options, async (t) => {
    const { exited, pid } = launch(t);
    await until(() => pid('uv') && pid('pnpm'), 'Servers did not start');
    process.kill(pid('uv'), 'SIGTERM');
    assert.equal((await exited)[0], 1);
    assert.equal(running(pid('pnpm')), false);
});

test('server-only forwards the flag and skips the frontend', options, async (t) => {
    const { child, exited, pid } = launch(t, 'server-only');
    await until(() => pid('uv'), 'Backend did not start');
    child.kill('SIGTERM');
    assert.equal((await exited)[0], 0);
    assert.equal(pid('pnpm'), undefined);
});
