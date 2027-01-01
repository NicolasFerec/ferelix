import workerUrl from "./discovery.worker?worker&url";
import type { LocalServer } from "../../web/src/services/lanDiscovery";

export function discover(signal: AbortSignal, found: (server: LocalServer) => void): Promise<boolean> {
    return new Promise((resolve) => {
        if (signal.aborted) return resolve(false);
        const worker = new Worker(workerUrl);
        const timeout = setTimeout(() => complete(false), 5000);
        function complete(available: boolean) {
            clearTimeout(timeout);
            signal.removeEventListener("abort", stop);
            worker.terminate();
            resolve(available);
        }
        function stop() {
            worker.postMessage("stop");
        }
        signal.addEventListener("abort", stop, { once: true });
        worker.onerror = (event) => {
            event.preventDefault();
            complete(false);
        };
        worker.onmessage = ({ data }) => {
            if (data.done) return complete(data.available);
            if (!signal.aborted) for (const server of data.servers) found(server);
        };
        worker.postMessage("start");
    });
}
