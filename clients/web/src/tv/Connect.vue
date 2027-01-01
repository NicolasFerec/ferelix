<script setup lang="ts">
import QrcodeVue from "qrcode.vue";
import { onBeforeUnmount, onMounted, ref } from "vue";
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
import { focus, restore } from "./navigation";
import Panel from "./Panel.vue";
import { runtime } from "./runtime";
import ServerDiscovery from "./ServerDiscovery.vue";
import Wordmark from "./Wordmark.vue";

const emit = defineEmits<{ connected: []; back: [] }>();
const { t } = useI18n();
const mode = ref<"accounts" | "server" | "login" | "pair">(accounts.value.length ? "accounts" : "server");
const server = ref(active.value?.server || accounts.value[0]?.server || "");
const pairButton = ref<HTMLButtonElement>();
function chooseServer(url: string) {
    server.value = url;
    error.value = "";
    focus(pairButton.value);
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
    code.value = password.value = error.value = "";
    busy.value = false;
}
function show(next: typeof mode.value) {
    cancel();
    mode.value = next;
    void restore();
}
function back() {
    if (mode.value === "pair" || mode.value === "login") show("server");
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
    if (status?.setup_complete !== true) throw Error("Server");
}
async function credentials() {
    if (busy.value) return;
    const id = ++epoch;
    busy.value = true;
    try {
        server.value = origin(server.value);
        await check(server.value);
        if (id === epoch) show("login");
    } catch {
        if (id === epoch) error.value = "missing";
    } finally {
        if (id === epoch) busy.value = false;
    }
}
async function submit(login = false) {
    if (busy.value) return;
    const id = ++epoch;
    busy.value = true;
    error.value = "";
    try {
        const base = origin(server.value);
        server.value = base;
        if (login) {
            const grant = await viewerLogin(base).login({
                ...installation,
                username: user.value,
                password: password.value,
            });
            if (!grant) throw Error("Login");
            if (epoch === id) {
                accept(base, grant);
                emit("connected");
            }
            return;
        }
        await check(base);
        if (id !== epoch) return;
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
        mode.value = "pair";
        void restore();
        async function poll() {
            if (epoch !== id) return;
            try {
                const grant = await viewerLogin(base).poll(result);
                if (epoch !== id) return;
                if (grant) {
                    ticket = undefined;
                    accept(base, grant);
                    emit("connected");
                } else timer = window.setTimeout(poll, 1800);
            } catch (e) {
                if (epoch === id) {
                    error.value = e instanceof HttpError && e.status === 410 ? "expired" : "error";
                    code.value = "";
                    void restore();
                }
            }
        }
        timer = window.setTimeout(poll, 1500);
    } catch (e) {
        if (epoch !== id) return;
        if (login && e instanceof HttpError && e.status === 428) {
            password.value = "";
            error.value = "temporaryPassword";
        } else error.value = e instanceof HttpError ? (e.status === 422 ? "version" : "denied") : "missing";
    } finally {
        if (epoch === id) busy.value = false;
    }
}
</script>
<template>
    <main class="welcome">
        <section>
            <Wordmark />
            <h1>{{ t("welcome") }}</h1>
        </section>
        <section class="box">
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
                        :readonly="busy"
                        type="url"
                        placeholder="https://ferelix.example.org"
                        @keydown.enter.prevent="submit()"
                /></label>
                <p>{{ t("hint") }}</p>
                <button ref="pairButton" type="button" class="primary" :disabled="busy" @click="submit()">
                    {{ t("pair") }}
                </button>
                <button type="button" @click="credentials">{{ t("credentials") }}</button>
                <ServerDiscovery v-if="runtime.discover" :busy="busy" @select="chooseServer" />
            </template>
            <template v-if="mode === 'login'">
                <h2>{{ t("signin") }}</h2>
                <p>{{ server }}</p>
                <button v-if="error === 'temporaryPassword'" type="button" :disabled="busy" @click="submit()">
                    {{ t("pair") }}
                </button>
                <input v-model="user" :placeholder="t('username')" />
                <input
                    v-model="password"
                    type="password"
                    :placeholder="t('password')"
                    @keydown.enter.prevent="submit(true)"
                />
                <button type="button" class="primary" :disabled="busy" @click="submit(true)">
                    {{ t("signin") }}
                </button>
            </template>
            <template v-if="mode === 'pair'">
                <template v-if="code">
                    <QrcodeVue
                        class="qr"
                        render-as="svg"
                        :value="server + '/tv?code=' + code"
                        :size="220"
                        :margin="3"
                    />
                    <h2 class="code">{{ code }}</h2>
                    <p>
                        {{ t("scan") }} <strong>{{ server }}/tv</strong>
                    </p>
                </template>
                <button
                    type="button"
                    v-else
                    @click="
                        show('server');
                        submit();
                    "
                >
                    {{ t("newCode") }}
                </button>
            </template>
            <p v-if="error" class="error">{{ t(error) }}</p>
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
