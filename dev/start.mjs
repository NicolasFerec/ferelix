import { fork } from 'node:child_process';

// The detached guardian owns the server groups. Even SIGKILL on this launcher
// closes the IPC channel, so cleanup does not depend on forwarding a signal.
const parent = process.ppid;
const guardian = fork(new URL('./guardian.mjs', import.meta.url), process.argv.slice(2), {
    detached: true, stdio: ['ignore', 'inherit', 'inherit', 'ipc'],
});

function stop() {
    if (guardian.connected) guardian.disconnect();
}
for (const signal of ['SIGINT', 'SIGTERM', 'SIGHUP']) process.on(signal, stop);

// pnpm or its shell can disappear without signalling this launcher.
const monitor = setInterval(() => {
    if (process.ppid !== parent) stop();
}, 1000);
monitor.unref();

guardian.on('error', (error) => {
    console.error(error.message);
    process.exitCode = 1;
    stop();
});
guardian.once('exit', (code) => {
    clearInterval(monitor);
    process.exitCode ||= code ?? 1;
});
