import { origin } from "./serverAddress";

// A DNS-SD PTR question sent from an ephemeral port requests a unicast mDNS
// reply (RFC 6762 §5.1). Ferelix's zeroconf responder includes SRV and A.
const service = "_ferelix._tcp.local";
export type LocalServer = { name: string; url: string };

export function question(id: number) {
    const labels = service.split(".").flatMap((label) => [label.length, ...new TextEncoder().encode(label)]);
    return new Uint8Array([id >> 8, id & 255, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, ...labels, 0, 0, 12, 0, 1]);
}

function localSender(sender: Uint8Array) {
    const [a, b] = sender;
    return (
        sender.length === 4 &&
        (a === 10 || (a === 172 && b >= 16 && b <= 31) || (a === 192 && b === 168) || (a === 169 && b === 254))
    );
}

export const discoveryPort = 45821;
export function broadcastQuestion() {
    const nonce = Array.from(crypto.getRandomValues(new Uint8Array(16)), (n) => n.toString(16).padStart(2, "0")).join(
        "",
    );
    return { nonce, packet: new TextEncoder().encode("FERELIX/1 " + nonce) };
}

export function readBroadcast(bytes: Uint8Array, nonce: string, sender: Uint8Array): LocalServer[] {
    if (!localSender(sender) || bytes.length > 1024) return [];
    try {
        const reply = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(bytes));
        if (reply?.ferelix !== 1 || reply.nonce !== nonce) return [];
        const { url, port } = reply;
        if ("url" in reply) {
            if (
                "port" in reply ||
                typeof url !== "string" ||
                url.length > 512 ||
                !url.startsWith("https://") ||
                new URL(url).port === "0" ||
                origin(url) !== url
            )
                return [];
            return [{ name: "Ferelix", url }];
        }
        if (!Number.isInteger(port) || port < 1 || port > 65535) return [];
        return [{ name: "Ferelix", url: `http://${sender.join(".")}:${port}` }];
    } catch {
        return [];
    }
}

export function readAnnouncement(bytes: Uint8Array, id: number, sender: Uint8Array): LocalServer[] {
    if (!localSender(sender)) return [];
    const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    const word = (offset: number) => view.getUint16(offset);
    const decoder = new TextDecoder();
    // Compression pointers may only refer back to a previously encoded label.
    function name(start: number, limit = bytes.length) {
        let offset = start,
            end = 0;
        const labels: string[] = [];
        for (let hops = 0; hops < 64 && offset < limit; hops++) {
            const size = bytes[offset++];
            if (!size) return { labels, end: end || offset };
            if ((size & 192) === 192) {
                if (offset >= limit) break;
                const target = word(offset - 1) & 16383;
                if (target < 12 || target >= offset - 1) break;
                if (!end) end = offset + 1;
                limit = offset - 1;
                offset = target;
            } else {
                if (size > 63 || offset + size > limit) break;
                labels.push(decoder.decode(bytes.subarray(offset, offset + size)));
                offset += size;
            }
        }
        throw Error("Invalid DNS name");
    }
    try {
        if (word(0) !== id || (word(2) & 0xfa0f) !== 0x8000 || word(4) !== 1) return [];
        const q = name(12);
        if (q.labels.join(".").toLowerCase() !== service || word(q.end) !== 12 || word(q.end + 2) !== 1) return [];
        const count = word(6) + word(8) + word(10);
        if (count > 128) return [];
        const instances = new Map<string, string>();
        const targets = new Map<string, { host: string; port: number }>();
        const hosts = new Set<string>();
        let pos = q.end + 4;
        for (let i = 0; i < count; i++) {
            const owner = name(pos);
            const key = owner.labels.join(".").toLowerCase();
            const type = word(owner.end);
            const data = owner.end + 10;
            pos = data + word(owner.end + 8);
            if (pos > bytes.length) return [];
            if ((word(owner.end + 2) & 32767) !== 1 || !view.getUint32(owner.end + 4)) continue;
            if (type === 12 && key === service) {
                const instance = name(data, pos);
                if (
                    instance.end === pos &&
                    instance.labels.length === 4 &&
                    instance.labels.slice(1).join(".").toLowerCase() === service
                ) {
                    const title = instance.labels[0].replace(/[\p{Cc}\p{Cf}]/gu, "").trim();
                    if (title) instances.set(instance.labels.join(".").toLowerCase(), title);
                }
            } else if (type === 33 && pos > data + 6) {
                const host = name(data + 6, pos);
                if (host.end === pos)
                    targets.set(key, { host: host.labels.join(".").toLowerCase(), port: word(data + 4) });
            } else if (type === 1 && pos === data + 4 && sender.every((part, index) => bytes[data + index] === part)) {
                hosts.add(key);
            }
        }
        const found: LocalServer[] = [];
        for (const [key, title] of instances) {
            const target = targets.get(key);
            if (target?.port && hosts.has(target.host))
                found.push({ name: title, url: `http://${sender.join(".")}:${target.port}` });
        }
        return found;
    } catch {
        return [];
    }
}
