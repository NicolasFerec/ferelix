<script setup lang="ts">
import QrcodeVue from "qrcode.vue";
import { nextTick, onBeforeUnmount, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { installationId } from "../services/accounts";
import {
    accept,
    accounts,
    active,
    forget,
    HttpError,
    origin,
    reorder,
    select,
    viewerLogin,
} from "../services/viewerAccounts";
import { focus, keyName, restore } from "./navigation";
import Panel from "./Panel.vue";
import { runtime } from "./runtime";
import ServerDiscovery from "./ServerDiscovery.vue";
import Wordmark from "./Wordmark.vue";

const emit = defineEmits<{ connected: []; back: [] }>();
const { t } = useI18n();
const mode = ref<"accounts" | "server" | "login">(accounts.value.length ? "accounts" : "server");
const server = ref(active.value?.server || accounts.value[0]?.server || "");
const secret = ref<HTMLInputElement>();
const username = ref<HTMLInputElement>();
const reveal = ref(false);
const pairingError = ref("");
async function togglePassword() {
    reveal.value = !reveal.value;
    await nextTick();
    focus(secret.value);
}
function chooseServer(url: string) {
    if (busy.value) return;
    server.value = url;
    void credentials();
}
function complete(e: KeyboardEvent, next: () => void) {
    if (e.isComposing || !["Done", "Enter"].includes(keyName(e))) return;
    e.stopPropagation();
    e.preventDefault();
    if (!e.repeat) next();
}
const user = ref(""),
    password = ref(""),
    error = ref(""),
    busy = ref(false),
    code = ref("");
let epoch = 0,
    timer: number,
    ticket: { code: string; secret: string } | undefined;
const installation = {
    device_id: localStorage.getItem("installation") || installationId(),
    device_type: "tizen" as const,
};
function cancel() {
    epoch++;
    clearTimeout(timer);
    if (ticket)
        void viewerLogin(server.value)
            .cancel(ticket)
            .catch(() => {});
    ticket = undefined;
    reveal.value = false;
    pairingError.value = code.value = password.value = error.value = "";
    busy.value = false;
}
function show(next: typeof mode.value) {
    cancel();
    mode.value = next;
    void restore();
}
function back() {
    if (mode.value === "login") show("server");
    else if (mode.value === "server" && accounts.value.length) show("accounts");
    else emit("back");
}
defineExpose({ back });
onMounted(() => restore());
onBeforeUnmount(cancel);
const privacy = ref(false),
    manage = ref(false),
    remove = ref(""),
    autoLogin = ref(localStorage.getItem("autoLogin") !== "false");
function toggleAuto() {
    autoLogin.value = !autoLogin.value;
    localStorage.setItem("autoLogin", String(autoLogin.value));
}
async function check(base: string) {
    const status = await viewerLogin(base).status();
    return status?.setup_complete === true;
}
async function credentials() {
    if (busy.value) return;
    if (!server.value.trim()) { void restore(); return; }
    const id = ++epoch;
    busy.value = true;
    error.value = "";
    try {
        const base = origin(server.value);
        const ready = await check(base);
        if (id !== epoch) return;
        if (!ready) {
            error.value = "notReady";
            void restore();
            return;
        }
        server.value = base;
        show("login");
        void pair();
    } catch {
        if (id === epoch) {
            error.value = "missing";
            void restore();
        }
    } finally {
        if (id === epoch) busy.value = false;
    }
}
async function submit() {
    if (busy.value) return;
    if (!user.value.trim()) return focus(username.value);
    if (!password.value) return focus(secret.value);
    const id = epoch;
    busy.value = true;
    error.value = "";
    reveal.value = false;
    secret.value?.blur();
    try {
        const grant = await viewerLogin(server.value).login({
            ...installation, username: user.value.trim(), password: password.value,
        });
        if (!grant) throw Error("Login");
        if (id === epoch) {
            accept(server.value, grant);
            cancel();
            emit("connected");
        }
    } catch (e) {
        if (id !== epoch) return;
        if (e instanceof HttpError && e.status === 428) {
            password.value = "";
            error.value = "temporaryPassword";
        } else error.value = e instanceof HttpError ? (e.status === 422 ? "version" : "denied") : "missing";
        focus(secret.value);
    } finally {
        if (epoch === id) busy.value = false;
    }
}
async function pair() {
    const id = epoch;
    const base = server.value;
    pairingError.value = "";
    try {
        const response = await viewerLogin(base).start({
            ...installation,
            name: runtime.name,
        });
        if (!response?.code || !response.secret) throw Error("Pairing");
        const result = { code: response.code, secret: response.secret };
        if (epoch !== id) {
            void viewerLogin(base)
                .cancel(result)
                .catch(() => {});
            return;
        }
        ticket = result;
        code.value = result.code;

        async function poll() {
            if (epoch !== id) return;
            try {
                const grant = await viewerLogin(base).poll(result);
                if (epoch !== id) return;
                if (grant) {
                    ticket = undefined;
                    accept(base, grant);
                    cancel();
                    emit("connected");
                } else timer = window.setTimeout(poll, 1800);
            } catch (e) {
                if (epoch === id) {
                    pairingError.value = e instanceof HttpError && e.status === 410 ? "expired" : "error";
                    code.value = "";
                    ticket = undefined;
                    void viewerLogin(base).cancel(result).catch(() => {});
                }
            }
        }
        timer = window.setTimeout(poll, 1500);
    } catch {
        if (id === epoch) pairingError.value = "error";
    }
}
</script>
<template>
    <main class="welcome" :class="{ authentication: mode === 'login' }">
        <section v-if="mode !== 'login'">
            <Wordmark />
            <h1>{{ t("welcome") }}</h1>
        </section>
        <section class="box" :class="{ signIn: mode === 'login', selectServer: mode === 'server' }">
            <template v-if="mode === 'accounts'">
                <h2>{{ t("choose") }}</h2>
                <button
                    type="button"
                    v-for="a in accounts"
                    :key="a.id"
                    @click="
                        select(a);
                        emit('connected');
                    "
                >
                    {{ a.username }} <small>{{ a.server }}</small>
                </button>
                <button type="button" @click="manage = true">
                    {{ t("web.accounts.reorder") }} · {{ t("web.accounts.removeLocal") }}
                </button>
                <button type="button" @click="toggleAuto">
                    {{ t("web.accounts.auto") }} {{ autoLogin ? "✓" : "−" }}
                </button>
                <button type="button" @click="show('server')">＋ {{ t("add") }}</button>
            </template>
            <template v-if="mode === 'server'">
                <h2>{{ t("connect") }}</h2>
                <label
                    >{{ t("url")
                    }}<input
                        v-model="server"
                        @input="error = ''"
                        :readonly="busy"
                        type="url"
                        placeholder="https://ferelix.example.org"
                        enterkeyhint="go"
                        @keydown="complete($event, credentials)"
                /></label>
                <p>{{ t("hint") }}</p>
                <p v-if="error" class="error" role="alert">{{ t(error) }}</p>
                <button type="button" class="primary" :disabled="busy" @click="credentials">
                    {{ t("continueServer") }}
                </button>
                <ServerDiscovery v-if="runtime.discover" :busy="busy" @select="chooseServer" />
            </template>
            <template v-if="mode === 'login'">
                <Wordmark />
                <h2>{{ t("signin") }}</h2>
                <p>{{ server }}</p>
                <form @submit.prevent="submit">
                    <label>{{ t("username") }}
                        <input ref="username" v-model="user" autocomplete="username"
                            autocapitalize="none" :spellcheck="false" enterkeyhint="next" @keydown="complete($event, () => focus(secret))" />
                    </label>
                    <label>{{ t("password") }}
                        <input ref="secret" v-model="password" :type="reveal ? 'text' : 'password'"
                            autocomplete="current-password" autocapitalize="none" autocorrect="off" :spellcheck="false"
                            enterkeyhint="go" @keydown="complete($event, submit)" />
                    </label>
                    <button type="submit" class="primary" :disabled="busy">{{ t("signin") }}</button>
                    <button type="button" @click="togglePassword">{{ t(reveal ? "hideSecret" : "showSecret") }}</button>
                </form>
            </template>
            <p v-if="error && mode !== 'server'" class="error" role="alert">{{ t(error) }}</p>
            <p v-if="busy">{{ t("connecting") }}…</p>
            <button
                type="button"
                v-if="
                    active || (mode !== 'server' && mode !== 'accounts') || (mode === 'server' && accounts.length)
                "
                @click="back"
            >
                {{ t("back") }}
            </button>
            <button type="button" @click="privacy = true">{{ t("privacy") }}</button>
        </section>
        <section v-if="mode === 'login'" class="pairing">
            <h2>{{ t("pair") }}</h2>
            <template v-if="code">
                <QrcodeVue class="qr" render-as="svg" :value="server + '/tv?code=' + code" :size="260" :margin="4" />
                <div class="code">{{ code }}</div>
                <p>{{ t("scan") }} <strong>{{ server }}/tv</strong></p>
            </template>
            <template v-else-if="pairingError">
                <p>{{ t(pairingError) }}</p>
                <button type="button" @click="pair(); restore()">{{ t("newCode") }}</button>
            </template>
            <p v-else>{{ t("loading") }}</p>
        </section>
        <Panel v-if="privacy" @close="privacy = false"
            ><h2>{{ t("privacy") }}</h2>
            <p>{{ t("privacyInfo") }}</p></Panel
        >
        <Panel
            v-if="manage"
            @close="
                manage = false;
                remove = '';
            "
        >
            <template v-if="remove"
                ><p>{{ t("removeAccount") }}</p>
                <button
                    type="button"
                    @click="
                        forget(remove);
                        remove = '';
                        manage = false;
                        show(accounts.length ? 'accounts' : 'server');
                    "
                >
                    {{ t("common.confirm") }}
                </button></template
            >
            <template v-else
                ><div v-for="(a, i) in accounts" :key="a.id">
                    {{ a.username }} · {{ a.server }}
                    <button
                        type="button"
                        :disabled="i === 0"
                        @click="
                            reorder(i, -1);
                            restore();
                        "
                    >
                        ↑
                    </button>
                    <button
                        type="button"
                        :disabled="i === accounts.length - 1"
                        @click="
                            reorder(i, 1);
                            restore();
                        "
                    >
                        ↓
                    </button>
                    <button
                        type="button"
                        @click="
                            remove = a.id;
                            restore();
                        "
                    >
                        {{ t("web.accounts.removeLocal") }}
                    </button>
                </div></template
            >
        </Panel>
    </main>
</template>
