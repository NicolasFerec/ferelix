import { ref } from "vue";
import { auth, bindAccountServer, getAccessToken, publicClient, refreshSession } from "../api/client";
import type { components } from "../api/types";
import { account, accounts as grants, moveAccount, forget as remove, selectAccount, storeGrant } from "./accounts";
import { SESSION_EXPIRED_EVENT } from "./authNavigation";

type Schema = components["schemas"];

import { runtime } from "../tv/runtime";

type Grant = Schema["TokenResponse"];
type Account = { server: string; username: string; refresh: string; id: string };
export const accounts = ref<Account[]>([]);

export function switchAccount() {
    location.replace((grants().length ? "/accounts" : "/login") + "?redirect=%2F%3Fmode%3Dtv");
}
function saved() {
    return grants().map((g) => ({
        id: g.session_id,
        refresh: g.refresh_token,
        server: g.server || location.origin,
        username: g.user.username,
    }));
}
export function initializeAccounts() {
    // Upgrade the refresh-only records from the original widget when selected.
    const legacy: Account[] = runtime.native ? JSON.parse(localStorage.getItem("accounts") || "[]") : [];
    accounts.value = [...saved(), ...legacy.filter((a) => !account(a.id))];
    if (!runtime.native) active.value = accounts.value.find((a) => a.id === account()?.session_id);

    window.addEventListener(SESSION_EXPIRED_EVENT, () => {
        if (!runtime.native) return switchAccount();
        if (active.value) forget(active.value.id);
    });
}
export const active = ref<Account>();

export function origin(input: string) {
    const value = input.trim();
    if (!value || value.startsWith("/") || value.includes("\\")) throw Error("URL");
    const u = new URL(/^https?:\/\//i.test(value) ? value : "https://" + value);
    if (!/^https?:$/.test(u.protocol) || u.username || u.password || u.search || u.hash) throw Error("URL");
    return u.origin + u.pathname.replace(/\/+$/, "");
}
export class HttpError extends Error {
    constructor(public status: number) {
        super(String(status));
    }
}
export function viewerLogin(server: string) {
    const base = () =>
        ({
            baseUrl: origin(server),
            credentials: "omit",
            redirect: "error",
            signal: AbortSignal.timeout(30000),
        }) as const;
    async function read<T>(request: Promise<{ response: Response; data?: T }>) {
        const { response, data } = await request;
        if (!response.ok) throw new HttpError(response.status);
        return data;
    }
    return {
        status: () => read(publicClient.GET("/api/v1/setup/status", base())),
        login: (body: Schema["LoginRequest"]) => read(publicClient.POST("/api/v1/auth/login", { ...base(), body })),
        start: (body: { device_id: string; device_type: "tizen"; name: string }) =>
            read(publicClient.POST("/api/v1/auth/pairing/start", { ...base(), body })),
        cancel: (body: { code: string; secret: string }) =>
            read(publicClient.POST("/api/v1/auth/pairing/cancel", { ...base(), body })),
        poll: (body: { code: string; secret: string }) =>
            read(publicClient.POST("/api/v1/auth/pairing/poll", { ...base(), body })),
    };
}
function persist() {
    localStorage.setItem("accounts", JSON.stringify(accounts.value.filter((a) => !account(a.id))));
    if (active.value) localStorage.setItem("current", active.value.id);
    else localStorage.removeItem("current");
}
export function select(entry?: Account) {
    active.value = entry;

    if (entry) {
        if (!account(entry.id)) {
            storeGrant({
                server: origin(entry.server),
                scope: "viewer",
                session_id: entry.id,
                access_token: "",
                refresh_token: entry.refresh,
                user: { username: entry.username },
            } as Grant & { server: string });
        }
        selectAccount(entry.id);
        bindAccountServer();
    }
    persist();
}
export function accept(server: string, grant: Grant) {
    if (grant.scope !== "viewer") throw Error("Viewer session required");
    storeGrant({ ...grant, server: origin(server) });
    moveAccount(grant.session_id, 0);
    accounts.value = [...saved(), ...accounts.value.filter((a) => !account(a.id))];
    select(accounts.value[0]);
}
export function reorder(index: number, delta: number) {
    const next = index + delta;
    if (index < 0 || next < 0 || next >= accounts.value.length) return;
    const [entry] = accounts.value.splice(index, 1);
    accounts.value.splice(next, 0, entry);
    moveAccount(entry.id, next);
    persist();
}
export function forget(id: string) {
    remove(id);
    accounts.value = accounts.value.filter((a) => a.id !== id);
    if (active.value?.id === id) select();
    persist();
}
export async function ensureAccess() {
    const entry = active.value;
    if (!entry) throw Error("Signed out");
    if (!getAccessToken()) await refreshSession();
    if (active.value !== entry) throw Error("Account changed");
}
export async function logout() {
    const a = active.value;
    if (!a) return;
    await auth.logout();
    if (!runtime.native) return switchAccount();
    forget(a.id);
}
