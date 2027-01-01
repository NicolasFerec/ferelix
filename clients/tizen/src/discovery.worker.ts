import { question, readAnnouncement } from "../../web/src/services/lanDiscovery";

// Samsung Emscripten 1.39.4.7, library_tizen_sockfs.js. These synchronous
// bindings are only available in a worker on supported TV firmware.
interface Address {
    bytes: Uint8Array;
    port: number;
}
declare const tizentvwasm: {
    NetAddress: new (family: string, bytes: Uint8Array, port: number) => Address;
    SockFlags: { SOCK_NONBLOCK: number };
    SocketsManager: {
        create(family: string, type: string, flags: number): number;
        sendTo(fd: number, data: Uint8Array, flags: number, destination: Address): number;
        recvFrom(fd: number, data: Uint8Array, flags: number): { bytesRead: number; peerAddress: Address };
        close(fd: number): void;
    };
};
let fd: number | undefined;
let timer: number;
function finish(available: boolean) {
    clearInterval(timer);
    if (fd !== undefined) {
        const socket = fd;
        fd = undefined;
        try {
            tizentvwasm.SocketsManager.close(socket);
        } catch {
            /* Worker shutdown also releases resources. */
        }
    }
    self.postMessage({ done: true, available });
}
self.onmessage = ({ data }) => {
    if (data === "stop") return finish(true);
    try {
        const { NetAddress, SocketsManager: sockets, SockFlags } = tizentvwasm;
        const destination = new NetAddress("af_inet", new Uint8Array([224, 0, 0, 251]), 5353);
        const id = crypto.getRandomValues(new Uint16Array(1))[0] || 1;
        const query = question(id);
        const buffer = new Uint8Array(9000);
        const socket = sockets.create("af_inet", "sock_dgram", SockFlags.SOCK_NONBLOCK);
        if (socket < 0) return finish(false);
        fd = socket;
        const send = () => sockets.sendTo(socket, query, 0, destination);
        if (send() !== query.length) return finish(false);
        let polls = 0;
        timer = self.setInterval(() => {
            if (++polls === 40) return finish(true);
            if (polls === 14) {
                try {
                    send();
                } catch {
                    /* Still accept late replies to the first question. */
                }
            }
            for (let i = 0; i < 8; i++) {
                try {
                    const { bytesRead, peerAddress } = sockets.recvFrom(socket, buffer, 0);
                    if (bytesRead <= 0) break;
                    if (peerAddress.port !== 5353) continue;
                    const servers = readAnnouncement(
                        buffer.subarray(0, bytesRead),
                        id,
                        new Uint8Array(peerAddress.bytes),
                    );
                    if (servers.length) self.postMessage({ servers });
                } catch {
                    break;
                } // Nonblocking recvFrom throws when the queue is empty.
            }
        }, 75);
    } catch {
        finish(false);
    }
};
