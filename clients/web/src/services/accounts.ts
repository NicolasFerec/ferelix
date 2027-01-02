import type { components } from "@/api/types";
import i18n from "@/i18n";

export type Grant = components["schemas"]["TokenResponse"];
export const MAX_ACCOUNTS = 5;
type StoredGrant = Grant & { position?: number; server?: string };
export function accountKey(grant: StoredGrant) {
    return grant.server ? grant.session_id : String(grant.user.id);
}
export const serverBase = () => account()?.server ?? "";
const prefix = "ferelix.account.";
const active = "ferelix.active";
const last = "ferelix.last";
export const autoKey = "ferelix.automatic";
export const automatic = () => localStorage.getItem(autoKey) === "1";
export const selected = () => sessionStorage.getItem(active);
export const account = (id = selected()): StoredGrant | null =>
    id ? JSON.parse(localStorage.getItem(prefix + id) ?? "null") : null;
const orderKey = "ferelix.accountOrder";
const savedOrder = (): string[] => (localStorage.getItem(orderKey) ?? "").split(",").filter(Boolean);

export function accounts() {
    const order = savedOrder();
    const rank = (entry: Grant) => {
        const index = order.indexOf(entry.session_id);
        return index < 0 ? order.length : index;
    };
    return Object.keys(localStorage)
        .filter((key) => key.startsWith(prefix))
        .map((key) => account(key.slice(prefix.length)))
        .filter((entry): entry is StoredGrant => !!entry)
        .sort((a, b) => rank(a) - rank(b) || (a.position ?? -1) - (b.position ?? -1));
}

// Keep presentation separate from credentials rotating in other tabs.
export function moveAccount(sessionId: string, destination: number) {
    const order = accounts().map((entry) => entry.session_id);
    const from = order.indexOf(sessionId);
    if (from < 0 || destination < 0 || destination >= order.length) return;
    order.splice(from, 1);
    order.splice(destination, 0, sessionId);
    localStorage.setItem(orderKey, order.join(","));
    channel?.postMessage(sessionId);
}
export const viewer = () => account()?.scope === "viewer";

export function installationId() {
    const key = "ferelix.installation";
    const id = localStorage.getItem(key) ?? Array.from(crypto.getRandomValues(new Uint32Array(4))).join("-");
    localStorage.setItem(key, id);
    return id;
}
export function installation() {
    const id = installationId();
    const browser = navigator.userAgent.match(/(Firefox|Edg|Chrome|Safari)\//)?.[1] ?? "Web";
    return {
        device_id: id,
        device_type: "web" as const,
        device_info: [window.ferelixDesktop ? "Ferelix Desktop" : browser, navigator.platform]
            .filter(Boolean)
            .join(" · ")
            .slice(0, 64),
    };
}

export function selectAccount(id: string) {
    if (selected() !== id) sessionStorage.removeItem("ferelix.home.v1");
    sessionStorage.setItem(active, id);
    localStorage.setItem(last, id);
}

export function startAccount() {
    // Older builds stored no position. Freeze their current display order once.
    accounts().forEach((entry, index) => {
        if (entry.position === undefined)
            localStorage.setItem(prefix + accountKey(entry), JSON.stringify({ ...entry, position: index }));
    });
    if (account()) return;
    sessionStorage.removeItem(active);
    const entries = accounts();
    const previous = localStorage.getItem(last);
    if (entries.length === 1) selectAccount(accountKey(entries[0]));
    else if (automatic() && previous && account(previous)) selectAccount(previous);
}

const channel = typeof BroadcastChannel !== "undefined" ? new BroadcastChannel("ferelix.accounts") : null;
export function storeGrant(grant: StoredGrant, activate = true, previousPosition?: number) {
    const id = accountKey(grant);
    const entries = accounts();
    const previous = account(id);
    if (!previous && entries.length >= MAX_ACCOUNTS) throw new Error(i18n.global.t("errors.accountLimitReached"));
    const position =
        previous?.position ?? previousPosition ?? Math.max(-1, ...entries.map((entry) => entry.position ?? -1)) + 1;
    localStorage.setItem(prefix + id, JSON.stringify({ ...grant, position }));
    if (activate) selectAccount(id);
    channel?.postMessage(id);
}

export function forget(id: string) {
    localStorage.removeItem(prefix + id);
    if (selected() === id) {
        sessionStorage.removeItem("ferelix.home.v1");
        sessionStorage.removeItem(active);
    }
    if (localStorage.getItem(last) === id) localStorage.removeItem(last);
    channel?.postMessage(id);
}

export function observeAccounts(change: () => void) {
    channel?.addEventListener("message", change);
    window.addEventListener("storage", change);
    return () => {
        channel?.removeEventListener("message", change);
        window.removeEventListener("storage", change);
    };
}

// On insecure LAN origins Web Locks can be unavailable. A bounded lease
// coordinates refreshes there. Always re-read the credential inside the lock.
export async function locked<T>(id: string, work: () => Promise<T>): Promise<T> {
    const key = "ferelix.refresh." + id;
    if (navigator.locks) return navigator.locks.request(key, work);
    const wait = () => new Promise((resolve) => setTimeout(resolve, 60));
    for (;;) {
        const expires = Number(localStorage.getItem(key));
        if (expires > Date.now() && expires < Date.now() + 20000) {
            await wait();
            continue;
        }
        const lease = String(Date.now() + 16000 + Math.random() * 1000);
        localStorage.setItem(key, lease);
        await wait();
        if (localStorage.getItem(key) !== lease) continue;
        try {
            return await work();
        } finally {
            if (localStorage.getItem(key) === lease) localStorage.removeItem(key);
        }
    }
}
