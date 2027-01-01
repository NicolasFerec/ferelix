<script setup lang="ts">
import { ref } from "vue";
import { useI18n } from "vue-i18n";
import { community, devicesApi, items, reader, segmentsApi, type TasteKind } from "../api/client";
import { logout } from "../services/viewerAccounts";
import { delays, rendering, sizes, storeRendering } from "./delivery";
import type { Schema } from "./media";
import { restore } from "./navigation";
import Panel from "./Panel.vue";

const { t, locale } = useI18n();
const emit = defineEmits<{ close: []; open: [id: number] }>();
const tabs = [
    "reader.activity",
    "reader.tastes",
    "accounts.devices",
    "skipOptions",
    "community.mine",
    "community.announcements",
    "rendering",
];
const tab = ref(-1),
    busy = ref(false),
    error = ref(""),
    offset = ref(0),
    search = ref(""),
    kind = ref("all"),
    password = ref("");
const devices = ref<Schema["ConnectedDevice"][]>([]),
    device = ref<Schema["ConnectedDevice"]>();
const activity = ref<Schema["ReaderActivity"][]>([]),
    remove = ref<Schema["ReaderActivity"]>();
const tastes = ref<Schema["TasteList"]>(),
    results = ref<Schema["TitleSearch"]>();
const skipping = ref<Schema["SkipPreferences"]>();
const issues = ref<Schema["PublicIssue"][]>([]),
    notices = ref<Schema["AnnouncementView"][]>([]);
async function run(action: () => Promise<void>) {
    if (busy.value) return;
    busy.value = true;
    error.value = "";
    try {
        await action();
    } catch (e) {
        error.value = (e as { status?: number }).status === 409 ? "web.reader.conflict" : "error";
    } finally {
        busy.value = false;
        void restore();
    }
}
async function load(n: number, page = 0) {
    tab.value = n;
    offset.value = page;
    device.value = undefined;
    password.value = "";
    remove.value = undefined;
    switch (n) {
        case 0:
            activity.value = await reader.activity(page * 30, 31);
            break;
        case 1:
            tastes.value = await reader.tastes();
            results.value = undefined;
            break;
        case 2:
            devices.value = await devicesApi.list();
            break;
        case 3:
            skipping.value = await segmentsApi.preferences();
            break;
        case 4:
            issues.value = await community.mine();
            break;
        case 5:
            notices.value = await community.notices();
            break;
    }
}
function find(page: number) {
    void run(async () => {
        results.value = await reader.search(
            search.value.trim(),
            locale.value,
            AbortSignal.timeout(30000),
            page,
            kind.value as TasteKind,
        );
        offset.value = page;
    });
}
function taste(title: Schema["TasteTitle"], add: boolean) {
    void run(async () => {
        const list = tastes.value!;
        tastes.value = await reader.saveTastes({
            revision: list.revision,
            titles: add ? [...list.titles, title] : list.titles.filter((x) => x.key !== title.key),
        });
    });
}
function clear(entry: Schema["ReaderActivity"]) {
    void run(async () => {
        if (entry.kind === "rating") await reader.rate(entry.item.id, null);
        else await items.setWatched(entry.item.id, false, entry.item.state_revision!);
        await load(0, offset.value);
    });
}
function revoke(d: Schema["ConnectedDevice"]) {
    void run(async () => {
        if (d.current) {
            await logout();
            emit("close");
            return;
        }
        if (!(await devicesApi.remove(d.id, password.value)).ok) throw Error();
        await load(2);
    });
}
function back() {
    if (device.value || remove.value) {
        device.value = undefined;
        password.value = "";
        remove.value = undefined;
        void restore();
    } else emit("close");
}
</script>
<template>
    <Panel @close="back">
        <h2>{{ t("web.reader.profile") }}</h2>
        <template v-if="device"
            ><p>{{ t("web.accounts.confirm", { name: device.name }) }}</p>
            <input
                v-if="!device.current"
                type="password"
                v-model="password"
                :placeholder="t('web.accounts.password')"
            />
            <button type="button" @click="revoke(device)">{{ t("common.confirm") }}</button></template
        >
        <template v-else-if="remove"
            ><p>{{ t(remove.kind === "rating" ? "web.reader.removeRating" : "web.reader.removeView") }}</p>
            <button type="button" @click="clear(remove)">{{ t("common.confirm") }}</button></template
        >
        <template v-else>
            <div class="tools">
                <button
                    type="button"
                    v-for="(key, n) in tabs"
                    :key="key"
                    :class="{ selected: tab === n }"
                    @click="run(() => load(n))"
                >
                    {{ t(["rendering", "skipOptions"].includes(key) ? key : "web." + key) }}
                </button>
            </div>
            <template v-if="tab === 6">
                <label
                    >{{ t("burn")
                    }}<select v-model="rendering.burn" @change="storeRendering">
                        <option :value="false">{{ t("auto") }}</option>
                        <option :value="true">{{ t("web.rules.yes") }}</option>
                    </select></label
                >
                <template v-if="!rendering.burn"
                    ><label
                        >{{ t("captionSize")
                        }}<select v-model="rendering.size" @change="storeRendering">
                            <option v-for="size in sizes" :key="size" :value="size">{{ size }}%</option>
                        </select></label
                    >
                    <label
                        >{{ t("delay")
                        }}<select v-model="rendering.delay" @change="storeRendering">
                            <option v-for="delay in delays" :key="delay" :value="delay">{{ delay }} ms</option>
                        </select></label
                    ></template
                >
            </template>
            <template v-if="tab === 0">
                <p v-if="!activity.length">{{ t("web.reader.empty") }}</p>
                <div v-for="a in activity.slice(0, 30)" :key="a.kind + a.item.id" class="panel-row">
                    <button type="button" @click="emit('open', a.item.id)">
                        {{ a.series_title }} {{ a.item.title }}
                    </button>
                    {{ t("web.reader." + a.kind) }} {{ a.stars }} ·
                    {{ new Date(a.date).toLocaleDateString(locale) }}
                    <button
                        type="button"
                        @click="
                            remove = a;
                            restore();
                        "
                    >
                        {{ t("common.delete") }}
                    </button>
                </div>
                <button type="button" v-if="offset" @click="run(() => load(0, offset - 1))">
                    {{ t("prev") }}
                </button>
                <button type="button" v-if="activity.length > 30" @click="run(() => load(0, offset + 1))">
                    {{ t("more") }}
                </button>
            </template>
            <template v-if="tab === 1 && tastes">
                <h2>{{ t("web.reader.selected") }}</h2>
                <button
                    type="button"
                    v-for="title in tastes.titles"
                    :key="title.key"
                    @click="taste(title, false)"
                >
                    {{ title.title }} {{ title.year }} ×
                </button>
                <div>
                    <input maxlength="120" v-model="search" :placeholder="t('web.reader.search')" />
                    <select v-model="kind">
                        <option value="all">{{ t("web.reader.all") }}</option>
                        <option value="movie">{{ t("web.reader.movies") }}</option>
                        <option value="series">{{ t("web.reader.series") }}</option>
                    </select>
                    <button type="button" @click="find(1)">{{ t("search") }}</button>
                </div>
                <p v-if="results?.offline">{{ t("web.reader.offline") }}</p>
                <button
                    type="button"
                    v-for="title in results?.titles"
                    :key="title.key"
                    :disabled="tastes.titles.some((x) => x.key === title.key)"
                    @click="taste(title, true)"
                >
                    ＋ {{ title.title }} {{ title.year }}
                </button>
                <button type="button" v-if="offset > 1" @click="find(offset - 1)">{{ t("prev") }}</button>
                <button type="button" v-if="results?.has_more" @click="find(offset + 1)">{{ t("more") }}</button>
            </template>
            <template v-if="tab === 2">
                <div v-for="d in devices" :key="d.id" class="panel-row">
                    {{ d.name }} ·
                    {{
                        d.current
                            ? t("web.accounts.here")
                            : t("web.accounts.seen", { date: new Date(d.last_seen_at).toLocaleString(locale) })
                    }}
                    <button
                        type="button"
                        @click="
                            device = d;
                            restore();
                        "
                    >
                        {{ t(d.current ? "logout" : "web.accounts.remove") }}
                    </button>
                </div>
            </template>
            <template v-if="tab === 3 && skipping">
                <label v-for="part in ['intro', 'credits'] as const" :key="part"
                    >{{ t("web.segments." + part) }}
                    <select v-model="skipping[part]">
                        <option v-for="mode in ['off', 'ask', 'auto']" :key="mode" :value="mode">
                            {{ t("web.segments." + mode) }}
                        </option>
                    </select></label
                >
                <button
                    type="button"
                    @click="
                        run(async () => {
                            skipping = await segmentsApi.save(skipping!);
                        })
                    "
                >
                    {{ t("save") }}
                </button>
            </template>
            <template v-if="tab === 4"
                ><div v-for="issue in issues" :key="issue.id" class="panel-row">
                    <button type="button" :disabled="!issue.item_id" @click="emit('open', issue.item_id!)">
                        {{ issue.title }}
                    </button>
                    {{ t("web.community." + issue.reason) }} · {{ t("web.community." + issue.status) }}
                    <p>{{ issue.reply }}</p>
                </div></template
            >
            <template v-if="tab === 5"
                ><div v-for="notice in notices" :key="notice.id" class="panel-row">
                    <h2>{{ notice.title }}</h2>
                    <p>{{ notice.message }}</p>
                    <button
                        type="button"
                        v-if="!notice.seen"
                        @click="
                            run(async () => {
                                await community.seen(notice.id, notice.revision);
                                await load(5);
                            })
                        "
                    >
                        {{ t("web.community.ack") }}
                    </button>
                </div></template
            >
        </template>
        <p v-if="busy">{{ t("loading") }}</p>
        <p v-if="error" class="error">{{ t(error) }}</p>
    </Panel>
</template>
