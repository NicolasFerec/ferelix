import { spawn } from 'node:child_process';
import { existsSync, readFileSync } from 'node:fs';
import { parseEnv } from 'node:util';
import { createServer } from 'node:net';
import { fileURLToPath } from 'node:url';
import { terminateProcessGroups } from './processes.mjs';

const root = fileURLToPath(new URL('../', import.meta.url));
process.chdir(root);
// Shell variables take precedence; component-local files override root files.
const shellEnv = { ...process.env };
function environment(directory) {
    const result = {};
    for (const file of ['.env', '.env.local', `${directory}/.env`, `${directory}/.env.local`]) {
        if (existsSync(file)) Object.assign(result, parseEnv(readFileSync(file, 'utf8')));
    }
    return { ...result, ...shellEnv };
}

async function assertFree(port) {
    for (const host of ['127.0.0.1', 'localhost']) await new Promise((resolve, reject) => {
        const server = createServer();
        server.once('error', () => reject(new Error(`Port ${port} already in use. Stop the existing server first.`)));
        server.listen(port, host, () => server.close(resolve));
    });
}

const processGroups = new Set();
let stopping = false;
function stop(code) {
    if (stopping) return;
    stopping = true;
    process.exitCode = code;
    if (process.connected) process.disconnect();
    void terminateProcessGroups(processGroups).catch((error) => {
        console.error('Could not stop development processes:', error.message);
        process.exitCode = 1;
    });
}

function run(command, args, directory, env, transient = false) {
    const child = spawn(command, args, { cwd: `${root}/${directory}`, env, stdio: 'inherit', detached: true });
    if (child.pid) processGroups.add(child.pid);
    return new Promise((resolve, reject) => {
        child.once('error', reject);
        child.once('exit', (code, signal) => {
            if (transient && code === 0) processGroups.delete(child.pid);
            if (code === 0 || stopping) resolve();
            else reject(new Error(`${command} ${args[0]} exited with ${signal ?? code}.`));
        });
    });
}

process.on('disconnect', () => stop(0));
for (const signal of ['SIGINT', 'SIGTERM', 'SIGHUP']) process.on(signal, () => stop(0));

async function start() {
    if (!process.connected) return stop(1);
    const serverOnly = process.argv.includes('--server-only');
    await assertFree(8005);
    if (!serverOnly) await assertFree(5187);
    if (stopping) return;

    // Migrations and server must use the same directory and environment.
    const backendEnv = environment('server');
    await run('uv', ['run', 'alembic', 'upgrade', 'head'], 'server', backendEnv, true);
    if (stopping) return;

    const webEnv = serverOnly ? null : environment('clients/web');
    const servers = [run('uv', ['run', 'uvicorn', 'app.main:app', '--reload', '--reload-dir', 'app', '--port', '8005'], 'server', backendEnv)];
    if (webEnv) servers.push(run('pnpm', ['dev', '--strictPort'], 'clients/web', webEnv));
    if (webEnv) console.log('Ferelix: http://localhost:5187');
    console.log('API: http://localhost:8005/docs');
    await Promise.race(servers);
    stop(0);
}

start().catch((error) => {
    console.error(error.message);
    stop(1);
});
