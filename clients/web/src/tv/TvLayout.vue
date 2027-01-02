<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, shallowRef, toRaw, watch } from "vue";
import { useI18n } from "vue-i18n";
import { type HistoryState, type RouteLocationAsRelativeGeneric, useRouter } from "vue-router";
import {
    auth,
    items as catalogue,
    community,
    libraries as libraryService,
    media,
    reader,
    type WatchlistSort,
    watchlist,
} from "../api/client";
import Icon from "../components/AdminIcon.vue";
import NextEpisodeScreen from "../components/player/NextEpisodeScreen.vue";
import { useHomeRows } from "../composables/useHomeRows";
import { usePlaybackCountdown } from "../composables/usePlaybackCountdown";
import { usePlaybackPreload } from "../composables/usePlaybackPreload";
import { useWatchlistArrivals } from "../composables/useWatchlistArrivals";
import { account as selectedAccount } from "../services/accounts";
import { cardDestination, fileProgress, fileResumePosition, remainingMinutes } from "../services/cardState";
import {
    childrenQuery,
    loadDetail,
    loadSaved,
    loadSeasonsPage,
    localSearch,
    remoteSearch,
    resolveSeason,
} from "../services/cataloguePages";
import { playableItem, playableNext, playbackPosition } from "../services/posterPlayback";
import { accounts, active, ensureAccess, logout, select, switchAccount } from "../services/viewerAccounts";
import { setSaved } from "../services/watchlist";
import Bulk from "./Bulk.vue";
import Community from "./Community.vue";
import Connect from "./Connect.vue";
import {
    type Card,
    catalogueQuery,
    type External,
    type Item,
    libraryQuery,
    type Row,
    workLink,
} from "./catalogue";
import { playbackProfile, rendering } from "./delivery";
import FileTracks from "./FileTracks.vue";
import { launchReady } from "./launch";
import { formatTime, type Schema } from "./media";
import { controls, focus, keyName, move, restore } from "./navigation";
import Panel from "./Panel.vue";
import Player from "./Player.vue";
import Profile from "./Profile.vue";
import { runtime } from "./runtime";
import Settings from "./Settings.vue";
import Toolbar from "./Toolbar.vue";
import Wordmark from "./Wordmark.vue";

const { t, locale } = useI18n();
const deviceLocale = locale.value;

type Target = {
    id: number;
    file: number;
    position: number;
    title: string;
    episode: boolean;
    videoIndex?: number;
    audio?: number;
    sub?: number;
    preloaded?: Schema["MediaFileSchema"];
    from?: number;
};
type Route = {
    view:
        | "home"
        | "settings"
        | "watchlist"
        | "search"
        | "library"
        | "item-detail"
        | "remote-episode"
        | "media-detail"
        | "remote-detail"
        | "person";
    external?: External;
    params?: string;
    episodeNumber?: number;
    season?: number;
    seasonPage?: number;
    remotePage?: number;
    offset?: number;
    arrival?: Schema["FollowedCard"];
    id?: number;
    name?: string;
    page?: number;
    q?: string;
    index?: number;
    focusKey?: string;
};
const route = ref<Route>({ view: "home" });
const drawer = ref(false);
const preferences = shallowRef<Schema["PlaybackPreferences"]>();
const sidebar = ref<HTMLElement>();
const viewer = ref<{ id: string }>();
const arrivals = useWatchlistArrivals(viewer);
const followedItems = new Map<number, Schema["FollowedCard"]>();
const remote = shallowRef<Schema["RemoteDetail"]>();
const person = shallowRef<Schema["PersonDetail"]>();
const extras = shallowRef<External[]>([]);
let matches: Schema["DiscoveryResults"]["results"];
const offline = ref(false),
    remoteMore = ref(false),
    pending = ref(false);
const tracks = ref<"audio" | "video" | "subs">();
const partial = ref(false);
const notices = ref<Schema["AnnouncementView"][]>([]);
const alert = computed(() => notices.value.find((n) => !n.seen));
let refreshTimer: number;
async function refreshIndicators() {
    const account = active.value;
    if (!account || document.hidden || signing.value) return;
    const messages = await community.notices().catch(() => null);
    if (account !== active.value) return;
    if (messages) notices.value = messages;
}
async function receipt(n: Schema["AnnouncementView"]) {
    try {
        await community.seen(n.id, n.revision);
        n.seen = true;
    } catch {
        actionError.value = true;
    }
}
const status = ref("");
const retryNext = shallowRef<Target>();
const seasons = ref<Item[]>([]);
const moreSeasons = ref(false);
const report = ref(false),
    profile = ref(false);
const selection = ref<number[]>([]);
const context = shallowRef<Card>();
const removeSaved = ref<External>();
function ifSaved(entry: External) {
    if (route.value.view === "watchlist") removeSaved.value = entry;
}
function removeTitle(entry: External) {
    removeSaved.value = undefined;
    void follow(entry.kind, entry.id, true);
}
const bulk = ref<number>();
const videoChoice = ref<number>();
const audioChoice = ref<number>(),
    subChoice = ref<number>();
const kind = computed(() =>
    libraries.value.find((l) => l.id === route.value.id)?.library_type === "tv_show" ? "series" : "movie",
);
const groups = computed(() =>
    [
        { name: t("web.discovery.people"), list: extras.value.filter((e) => e.kind === "person") },
        {
            name: t(route.value.view === "watchlist" ? "web.watchlist.unavailable" : "web.discovery.remote"),
            list: extras.value.filter((e) => e.kind !== "person"),
        },
    ].filter((g) => g.list.length),
);
const credits = computed(() =>
    (detail.value || remote.value)?.credits?.filter((c) => c.source === "tmdb" && Number(c.id) > 0),
);
function external(entry: External) {
    go({ view: entry.kind === "person" ? "person" : "remote-detail", id: entry.id, external: entry });
}
function menuFor(card: Card) {
    if (itemId(card) && !("kind" in card && card.remote)) context.value = card;
}
function openCard(card: Card) {
    const id = itemId(card);
    if (selection.value.length) {
        if (id && id > 0 && !("kind" in card && card.remote)) toggle(id);
        return;
    }
    const destination = cardDestination(card);
    navigate(destination, {
        arrival:
            route.value.view === "watchlist" ||
            (route.value.view === "home" && rows.value.some((row) => row.saved && row.items.includes(card)))
                ? followedItems.get(id ?? 0)
                : undefined,
    });
}
function toggle(id: number) {
    if (selection.value.includes(id)) selection.value = selection.value.filter((x) => x !== id);
    else if (selection.value.length < 100) selection.value.push(id);
    context.value = undefined;
}
async function discover(id: number, n: number) {
    pending.value = true;
    offline.value = false;
    try {
        const data = await remoteSearch(
            route.value.q || "",
            locale.value,
            n,
            AbortSignal.timeout(30000),
            n === 1 ? undefined : matches,
        );
        if (id !== revision) return;
        matches = data.results;
        extras.value = matches.map((c) =>
            "name" in c ? { id: c.id, kind: "person", title: c.name, poster: c.portrait } : c,
        );
        offline.value = !!data.offline;
        remoteMore.value = !!data.has_more;
        if (!data.offline) {
            if (n < (route.value.remotePage || 1) && data.has_more) return await discover(id, n + 1);
            route.value.remotePage = n;
        }
    } catch {
        if (id === revision) offline.value = true;
    } finally {
        if (id === revision) pending.value = false;
    }
}
function apply(params: string, offset = 0) {
    route.value = { ...route.value, params, offset, page: 0, index: undefined, focusKey: undefined };
    void load();
}
function browse(row: Row) {
    if (row.saved) return go({ view: "watchlist" });
    const data = row.browse;
    if (!data) return;
    const lib = libraries.value.find((l) => l.id === data.library_id);
    go({
        view: "library",
        name: data.display_name,
        id: data.library_id,
        params: libraryQuery(data.library_id, lib?.library_type === "tv_show" ? "series" : "movie", data),
    });
}
function play(restart = false) {
    if (!target.value) return;
    save();
    playing.value = {
        ...target.value,
        position: restart ? 0 : target.value.position,
        videoIndex: videoChoice.value,
        audio: audioChoice.value,
        sub: subChoice.value,
        preloaded: file.value,
    };
}
async function follow(kind: string, id: number, remove = false) {
    if (updating.value) return;
    updating.value = true;
    const rev = revision;
    save();
    try {
        await setSaved({ target: { kind: kind as "movie" | "series", tmdb_id: id } }, !remove, locale.value);
        if (rev === revision) await load();
    } catch {
        if (rev === revision) actionError.value = true;
    } finally {
        updating.value = false;
    }
}
async function acknowledge(f: Schema["FollowedCard"]) {
    try {
        await watchlist.acknowledge(f);
        if (followedItems.get(f.item_id ?? f.item?.id ?? 0) === toRaw(f)) {
            f.new_arrival = false;
            arrivals.value = Math.max(0, arrivals.value - 1);
        }
    } catch {
        /* Retry on next opening. */
    }
}
const preview = shallowRef<Schema["ItemDetailSchema"]>();
const highlighted = shallowRef<Card>();
let timer: number | undefined;
let origin: HTMLElement | undefined;
function highlight(card?: Card) {
    if (card && highlighted.value === card) return;
    clearTimeout(timer);
    preview.value = undefined;
    highlighted.value = card;
    if (!card || route.value.view !== "home") return;
    const id = itemId(card);
    if (!id || id < 0) return;
    timer = window.setTimeout(async () => {
        try {
            const info = await catalogue.get(id);
            if (highlighted.value === card) preview.value = info;
        } catch {
            // Keep the lightweight card visible if its detail is unavailable.
        }
    }, 140);
}
function metadata(info: Schema["ItemDetailSchema"]) {
    const mins = Math.round((info.duration_seconds || 0) / 60);
    const duration =
        mins >= 60 ? Math.floor(mins / 60) + "h" + String(mins % 60).padStart(2, "0") : mins ? mins + " min" : "";
    return [info.year, duration, info.age_rating, ...(info.genres || []).map((g) => g.name).slice(0, 3)]
        .filter(Boolean)
        .join("   ·   ");
}
function progress(card: Card) {
    const value =
        "kind" in card
            ? card.resume_active
                ? card.progress_percent
                : 0
            : card.user_view?.resume_active === false
              ? 0
              : fileProgress(card);
    return Math.max(0, Math.min(100, value || 0));
}
function caption(card: Card, continuing: boolean) {
    const minutes = "kind" in card && remainingMinutes(card);
    return [
        card.episode_number != null ? "S" + card.season_number + " · E" + card.episode_number : card.year,
        minutes ? t("remaining", { minutes }) : continuing && card.episode_number != null ? t("next") : "",
    ]
        .filter(Boolean)
        .join(" · ");
}
function openMenu() {
    origin = document.activeElement as HTMLElement;
    drawer.value = true;
    focus(
        sidebar.value?.querySelector<HTMLButtonElement>(".selected") ??
            sidebar.value?.querySelector("button") ??
            undefined,
    );
}
function closeMenu() {
    drawer.value = false;
    if (origin && controls().includes(origin)) focus(origin);
    else void restore();
}
const router = useRouter();
const home = useHomeRows(false);
const off = router.afterEach((_to, _from, failure) => {
    if (failure || !active.value) return;
    const saved = router.options.history.state.screen as unknown as Partial<Route>;
    const id = Number(_to.params.id) || undefined;
    const view = _to.name as Route["view"];
    route.value = { ...saved, view, id, episodeNumber: Number(_to.params.number) || undefined };
    if (view === "remote-detail" || view === "person") {
        route.value.external = {
            id: id!,
            kind: view === "person" ? "person" : (_to.params.kind as "movie" | "series"),
            title: "",
        };
    }
    void load();
});
onUnmounted(off);
const rows = shallowRef<Row[]>([]);
const libraries = shallowRef<Schema["LibrarySchema"][]>([]);
const detail = shallowRef<Schema["ItemDetailSchema"]>();
const target = shallowRef<Target>();
const playing = shallowRef<Target>();
const upcoming = shallowRef<{ episode: Item; target: Target }>();
const countdown = usePlaybackCountdown(() => leaveNext(true));
function stopHiddenCountdown() {
    if (document.hidden) countdown.cancel();
    else void refreshIndicators();
}
function leaveNext(play: boolean) {
    countdown.cancel();
    const pending = upcoming.value;
    upcoming.value = undefined;
    if (play && pending) playing.value = pending.target;
    else void load();
}
function showNext(episode: Item, target: Target, autoplay: boolean) {
    upcoming.value = { episode, target };
    if (autoplay && !document.hidden) countdown.start();
}
const file = shallowRef<Schema["MediaFileSchema"]>();
usePlaybackPreload(
    () => {
        const choice = target.value;
        if (!choice || file.value?.id !== choice.file || playing.value) return;
        return {
            id: choice.file,
            file: file.value,
            position: choice.position,
            tracks: { video: videoChoice.value, audio: audioChoice.value, subtitle: subChoice.value },
            burn: rendering.value.burn,
        };
    },
    async (source, tracks) =>
        (await playbackProfile(
            source,
            tracks?.video,
            tracks?.audio ?? -1,
            tracks?.subtitle ?? -2,
            0,
            false,
        )) as Schema["PlaybackInfoRequest"],
);
const updating = ref(false);
const actionError = ref(false);
async function update(action: "watchlist" | "watched" | "rating", stars?: number) {
    const d = detail.value;
    if (updating.value) return;
    if (!d && file.value) {
        const f = file.value;
        const rev = revision;
        updating.value = true;
        try {
            if (action === "watched") await media.setWatched(f.id, !f.watched);
            else await setSaved({ mediaId: f.id }, !f.in_watchlist, locale.value);
            if (rev === revision) await load();
        } catch {
            if (rev === revision) actionError.value = true;
        } finally {
            updating.value = false;
        }
        return;
    }
    if (!d) return;
    updating.value = true;
    actionError.value = false;
    const id = revision;
    save();
    try {
        if (action === "watchlist")
            await setSaved(
                {
                    mediaId: d.playable_file_id,
                    target: d.followed_tmdb_id
                        ? { kind: d.kind as "movie" | "series", tmdb_id: d.followed_tmdb_id }
                        : undefined,
                },
                !d.in_watchlist,
                locale.value,
            );
        else if (action === "rating") await reader.rate(d.id, d.my_rating === stars ? null : stars!);
        else await catalogue.setWatched(d.id, !d.watched, d.state_revision!);
        if (id === revision) await load();
    } catch (e) {
        if (id !== revision) return;
        if ((e as { status?: number }).status === 409) await load();
        if (detail.value?.id === d.id) actionError.value = true;
    } finally {
        updating.value = false;
    }
}
const connection = ref<InstanceType<typeof Connect>>();
const player = ref<InstanceType<typeof Player>>();
const more = ref(false),
    loading = ref(false),
    failed = ref(false),
    query = ref(""),
    signing = ref(false),
    exit = ref(false);
let revision = 0;
const seed = Math.floor(Math.random() * 4294967295);
const cast = computed(() =>
    detail.value?.credits
        ?.filter((c) => c.group === "cast" || c.department === "Acting" || c.character)
        .slice(0, 6)
        .map((c) => c.name)
        .join(" · "),
);
function image(path?: string | null) {
    return catalogue.artworkUrl(path) ?? undefined;
}
function itemId(c: Card) {
    return "kind" in c ? c.id : c.item_id;
}
function label(c: Card) {
    const prefix = c.episode_number != null ? "S" + (c.season_number ?? 0) + " E" + c.episode_number + " · " : "";
    return prefix + (c.title || ("file_name" in c ? c.file_name : ""));
}
function save() {
    const el = document.activeElement as HTMLElement;
    route.value.focusKey = el?.dataset.focus;
    route.value.index = controls().indexOf(el);
}
function go(next: Route) {
    const params = next.id
        ? { id: next.id, ...(next.view === "remote-detail" ? { kind: next.external!.kind } : {}) }
        : {};
    navigate({ name: next.view, params }, next);
}
function navigate(destination: RouteLocationAsRelativeGeneric, next: Partial<Route>) {
    if (drawer.value) {
        route.value.focusKey = origin?.dataset.focus;
        route.value.index = origin ? controls().indexOf(origin) : 0;
    } else save();
    drawer.value = false;
    const history = router.options.history;
    history.replace(history.location, { screen: toRaw(route.value) as unknown as HistoryState });
    void router.push({ ...destination, force: true, state: { screen: next as unknown as HistoryState } });
}
function page(n: number) {
    const keep = route.value.view !== "search" || route.value.q === query.value.trim();
    route.value = {
        ...route.value,
        page: n,
        index: undefined,
        q: query.value.trim(),
        remotePage: undefined,
        focusKey: undefined,
    };
    void load(keep);
}
function connected() {
    signing.value = false;
    route.value = { view: "home" };
    if (router.currentRoute.value.name && router.currentRoute.value.name !== "home")
        void router.replace({ name: "home" });
    notices.value = [];
    retryNext.value = undefined;
    libraries.value = [];
    followedItems.clear();
    arrivals.value = 0;
    viewer.value = undefined;
    void ensureAccess()
        .then(() => {
            viewer.value = active.value;
            return refreshIndicators();
        })
        .catch(() => {});
    void load();
}
function continuation(c: Schema["ContinuationResponse"]): Target | undefined {
    const ready = playableNext(c);
    if (ready && c.item)
        return {
            id: c.item.id,
            title:
                c.item.episode_number != null
                    ? [
                          t("items.seasonNumber", { number: c.item.season_number }),
                          t("items.episodeLabel", { episode: c.item.episode_number }),
                          c.item.title,
                      ].join(" · ")
                    : label(c.item),
            file: ready.media_file_id,
            episode: c.item.kind === "episode",
            position: c.position_seconds,
        };
}
async function load(preserveSelection = false) {
    const id = ++revision;
    const r = route.value;
    loading.value = true;
    failed.value = more.value = false;
    highlight();
    rows.value = [];
    seasons.value = [];
    moreSeasons.value = false;
    status.value = "";
    partial.value = false;
    context.value = undefined;
    removeSaved.value = undefined;
    if (preserveSelection !== true) selection.value = [];
    bulk.value = undefined;
    report.value = false;
    extras.value = [];
    pending.value = false;
    remoteMore.value = false;
    offline.value = false;
    person.value = undefined;
    remote.value = undefined;
    videoChoice.value = undefined;
    audioChoice.value = undefined;
    subChoice.value = undefined;
    file.value = undefined;
    actionError.value = false;
    target.value = detail.value = undefined;
    query.value = r.q || "";
    try {
        await ensureAccess();
        if (id !== revision) return;
        const language = selectedAccount()?.user.language;
        locale.value = language === "fr" || language === "en" ? language : deviceLocale;
        if (r.view === "home") {
            const [libs] = await Promise.all([libraryService.getLibraries().catch(() => null), home.loadRows()]);
            if (id !== revision) return;
            if (libs) libraries.value = libs;
            const shelves = home.rows.value;
            followedItems.clear();
            const tracked = [];
            for (const f of home.followed.value)
                if (f.item) {
                    followedItems.set(f.item.id, f);
                    tracked.push(f.item);
                }
            rows.value = [
                { name: t("resume"), items: home.continueWatchingItems.value },
                { name: t("watchlist"), items: [...tracked, ...home.watchlistItems.value], saved: true },
                ...(shelves ?? []).map((s) => ({ name: s.display_name, items: s.items, browse: s })),
            ].filter((s) => s.items.length);
            partial.value = home.partial.value || !libs;
            failed.value = !rows.value.length && partial.value;
        } else if (r.external) {
            const e = r.external;
            if (e.kind === "person") {
                const data = await reader.person(e.id, locale.value, AbortSignal.timeout(30000));
                if (id !== revision) return;
                person.value = data;
                if (data.available.length)
                    rows.value = [{ name: t("web.reader.onServer"), items: data.available }];
                extras.value = data.works.flatMap((w) => {
                    const link = workLink(w);
                    return link && !w.item_id ? [link] : [];
                });
                offline.value = data.offline;
            } else {
                const data = await reader.remoteDetail(e.kind, e.id, locale.value, AbortSignal.timeout(30000));
                if (id === revision) remote.value = data;
            }
        } else if (r.view === "media-detail") {
            const data = await media.getMediaFile(r.id!);
            if (id !== revision) return;
            file.value = data;
            target.value = {
                id: 0,
                file: data.id,
                position: fileResumePosition(data),
                title: label(data),
                episode: false,
            };
        } else if (r.view === "library" && !r.params) {
            const data = await libraryService.getLibraryRows(r.id!, undefined, seed);
            if (id === revision)
                rows.value = data
                    .filter((s) => s.items.length)
                    .map((s) => ({ name: s.display_name, items: s.items, browse: s }));
        } else if (r.view === "settings") {
            const data = await auth.getPlaybackPreferences();
            if (id === revision) preferences.value = data;
        } else if (r.view === "watchlist") {
            const result = await loadSaved(
                r.page || 0,
                (new URLSearchParams(r.params).get("sort") || "added") as WatchlistSort,
                AbortSignal.timeout(30000),
            );
            if (id !== revision) return;
            if (!result.available.length && !result.unavailable.length && r.page) {
                page(r.page - 1);
                return;
            }
            const items = result.available.flatMap<Card>(({ card }) =>
                "tmdb_id" in card ? (card.item ? [card.item] : []) : [card],
            );
            extras.value = (result.unavailable ?? []).flatMap(({ card }) =>
                "tmdb_id" in card
                    ? [
                          {
                              id: card.tmdb_id,
                              kind: card.kind,
                              title: card.title,
                              poster: card.poster,
                              year: card.year,
                          },
                      ]
                    : [],
            );
            followedItems.clear();
            for (const { card } of result.available) {
                if ("tmdb_id" in card && card.item) followedItems.set(card.item.id, card);
            }
            more.value = result.has_more;
            rows.value = items.length ? [{ name: t("web.watchlist.available"), items }] : [];
        } else {
            let filter = catalogueQuery(r.params || "");
            let name = r.name || t("inLibraries");
            if (r.view === "search" && !r.q) return;
            if (r.view === "item-detail" || r.view === "remote-episode") {
                const d = await loadDetail(r.id!, r.episodeNumber, AbortSignal.timeout(30000));
                if (id !== revision) return;
                detail.value = d;
                if (r.arrival?.new_arrival) void acknowledge(r.arrival);
                if (playableItem(d, null) && d.playable_file_id)
                    target.value = {
                        id: d.id,
                        title: label(d),
                        file: d.playable_file_id,
                        position: playbackPosition(d, null),
                        episode: d.kind === "episode",
                    };
                if (d.kind === "movie" || d.kind === "episode") return;
                filter = childrenQuery(d, d.id);
                name = d.kind === "series" && d.episode_layout !== "direct" ? t("seasons") : t("episodes");
                const c = await catalogue.continuation(d.id, "continue");
                if (id !== revision) return;
                target.value = continuation(c);
                if (c.status !== "ready") status.value = t("items.continuation." + c.status);
                if (d.kind === "series" && d.episode_layout !== "direct") {
                    const list = await loadSeasonsPage(
                        d.id,
                        (r.seasonPage || 0) * 48,
                        48,
                        AbortSignal.timeout(30000),
                    );
                    if (id !== revision) return;
                    seasons.value = list.slice(0, 48).filter((i) => i.kind === "season");
                    moreSeasons.value = list.length > 48;
                    const direct = r.season === 0 && d.episode_layout === "mixed";
                    const chosen = direct
                        ? undefined
                        : await resolveSeason(
                              d.id,
                              seasons.value,
                              r.season,
                              r.seasonPage ? undefined : c.item,
                              AbortSignal.timeout(30000),
                          );
                    if (id !== revision) return;
                    if (chosen && !seasons.value.some((season) => season.id === chosen.id))
                        seasons.value.push(chosen);
                    const selected = chosen?.id;
                    if (selected || d.episode_layout === "mixed") {
                        r.season = selected || 0;
                        filter = childrenQuery(d, selected || d.id);
                        name = t("episodes");
                    }
                } else if (d.kind === "collection") name = t("items.collectionTitles");
            }
            const skip = (r.offset || 0) + (r.page || 0) * 48;
            const cards =
                r.view === "search"
                    ? await localSearch(r.q!, skip, 48, AbortSignal.timeout(30000))
                    : await catalogue.list({ ...filter, limit: 49, skip });
            if (id !== revision) return;
            more.value = cards.length > 48;
            rows.value = cards.length ? [{ name, items: cards.slice(0, 48) }] : [];
            if (r.view === "search") {
                if (r.index != null) await discover(id, 1);
                else void discover(id, 1);
            }
        }
    } catch {
        if (id === revision) failed.value = true;
    } finally {
        if (id === revision) {
            if (target.value && !file.value && !failed.value) {
                void media
                    .getMediaFile(target.value.file)
                    .then((data) => {
                        if (id === revision) file.value = data;
                    })
                    .catch(() => {
                        /* Playback retries the file lookup when requested. */
                    });
            }
            loading.value = false;
            await nextTick();
            if (
                id === revision &&
                !drawer.value &&
                !exit.value &&
                !signing.value &&
                !profile.value &&
                !document.querySelector("dialog[open]")
            ) {
                const matched = r.focusKey && controls().find((el) => el.dataset.focus === r.focusKey);
                if (matched) focus(matched);
                else if (r.index == null && target.value && !failed.value)
                    focus(document.querySelector<HTMLButtonElement>(".hero .primary") ?? undefined);
                else if (
                    r.index == null &&
                    ["home", "watchlist", "library"].includes(r.view) &&
                    rows.value.length
                )
                    focus(document.querySelector<HTMLButtonElement>(".card") ?? undefined);
                else await restore(r.index);
            }
        }
    }
}
function season(id?: number, seasonPage = route.value.seasonPage) {
    route.value = { ...route.value, season: id, seasonPage, page: 0, index: 0, focusKey: undefined };
    void load();
}
async function finish(next: boolean) {
    const last = playing.value;
    playing.value = undefined;
    if (next && last?.episode && active.value) {
        const id = ++revision;
        loading.value = true;
        try {
            const [response, prefs] = await Promise.all([
                catalogue.continuation(last.id, "next"),
                auth.getPlaybackPreferences().catch(() => null),
            ]);
            if (id !== revision) return;
            const result = continuation(response);
            if (result && response.item && result.id !== last.id) {
                showNext(response.item, { ...result, from: last.id }, prefs?.autoplay_next_episode === true);
                loading.value = false;
                return;
            }
        } catch {
            if (id === revision) {
                loading.value = false;
                retryNext.value = last;
                return;
            }
        }
        if (id !== revision) return;
    }
    if (active.value) void load();
}
async function disconnect() {
    try {
        await logout();
    } catch {
        failed.value = true;
        void restore();
    }
}
watch(active, (value) => {
    if (!value) {
        viewer.value = undefined;
        target.value = undefined;
        file.value = undefined;
        retryNext.value = undefined;
        notices.value = [];
        rows.value = [];
        countdown.cancel();
        upcoming.value = undefined;
        drawer.value = false;
        revision++;
        profile.value = false;
        report.value = false;
        tracks.value = undefined;
        selection.value = [];
        bulk.value = undefined;
        context.value = undefined;
        signing.value = true;
        playing.value = undefined;
        loading.value = false;
    }
});
function back() {
    if (selection.value.length) {
        selection.value = [];
        return;
    }
    if (upcoming.value) return leaveNext(false);
    if (exit.value) {
        exit.value = false;
        void restore();
        return;
    }
    if (signing.value && active.value) {
        signing.value = false;
        void load();
        return;
    }
    if (route.value.view !== "home" && active.value) {
        router.back();
        return;
    }
    exit.value = true;
    void restore();
}
let hold: number | undefined;
let pressed: HTMLButtonElement | undefined;
let launchKeyHeld = false;
function release(e: KeyboardEvent) {
    if (keyName(e) !== "Enter") return;
    launchKeyHeld = false;
    clearTimeout(hold);
    if (pressed?.isConnected && document.activeElement === pressed) pressed.click();
    pressed = undefined;
}
function key(e: KeyboardEvent) {
    if (document.querySelector("dialog[open]")) return;
    const k = keyName(e);
    if (selection.value.length && (k === "ContextMenu" || k === "MediaPlayPause")) {
        e.preventDefault();
        bulk.value = -1;
        return;
    }
    if (player.value) {
        // Some Samsung remotes repeat OK without setting KeyboardEvent.repeat.
        if (k === "Enter" && launchKeyHeld) {
            e.preventDefault();
            return;
        }
        player.value.key(e);
        return;
    }
    if (
        e.target instanceof HTMLSelectElement &&
        (k === "Enter" || (e.target.closest(".preferences") && ["ArrowRight", "ArrowLeft"].includes(k)))
    )
        return;
    if (sidebar.value && drawer.value) {
        e.preventDefault();
        const buttons = Array.from(sidebar.value.querySelectorAll("button"));
        const index = buttons.indexOf(document.activeElement as HTMLButtonElement);
        if (k === "ArrowUp" || k === "ArrowDown") focus(buttons[index + (k === "ArrowUp" ? -1 : 1)]);
        if (k === "Escape" || k === "Backspace" || k === "ArrowRight") closeMenu();
        if (k === "Enter" && !e.repeat) buttons[index]?.click();
        return;
    }
    if (e.target instanceof HTMLInputElement) {
        if (sidebar.value && k === "ArrowLeft" && e.target.selectionStart === 0) {
            e.preventDefault();
            openMenu();
            return;
        }
        if (k === "ArrowLeft" || k === "ArrowRight" || k === "Backspace") return;
        if (
            route.value.view === "search" &&
            sidebar.value &&
            k === "ArrowDown" &&
            document.querySelector(".grid .card")
        ) {
            e.preventDefault();
            focus(document.querySelector<HTMLButtonElement>(".grid .card")!);
            return;
        }
        if (sidebar.value && k === "Done") {
            e.preventDefault();
            page(0);
            return;
        }
        if (k === "Cancel" || k === "Done") {
            e.target.blur();
            move("ArrowDown");
            return;
        }
    }
    if (k === "Escape" || (k === "Backspace" && !(e.target instanceof HTMLInputElement))) {
        e.preventDefault();
        if (!exit.value && connection.value) connection.value.back();
        else back();
    } else if (k.startsWith("Arrow")) {
        e.preventDefault();
        if (sidebar.value && k === "ArrowLeft" && !controls().includes(document.activeElement as HTMLElement))
            openMenu();
        else if (!move(k) && sidebar.value && k === "ArrowLeft") openMenu();
    } else if (k === "Enter" && e.target instanceof HTMLButtonElement) {
        e.preventDefault();
        if (e.repeat) return;
        if (e.target.matches(".card[data-local]")) {
            pressed = e.target;
            hold = window.setTimeout(() => {
                pressed?.dispatchEvent(new Event("contextmenu"));
                pressed = undefined;
            }, 550);
        } else {
            e.target.click();
            if (runtime.native && playing.value) launchKeyHeld = true;
        }
    }
}
function quit() {
    runtime.exit();
    exit.value = false;
    void restore();
}
onMounted(() => {
    const stop = watch([signing, loading, failed], ([login, busy, error]) => {
        if (launchReady(login, !busy, error)) {
            stop();
            document.dispatchEvent(new Event("ferelix:ready"));
        }
    }, { flush: "post" });
    refreshTimer = window.setInterval(refreshIndicators, 60000);
    document.addEventListener("visibilitychange", stopHiddenCountdown);
    window.addEventListener("keydown", key);
    window.addEventListener("keyup", release);
    if (!runtime.native) {
        connected();
        return;
    }
    const current = accounts.value.find((a) => a.id === localStorage.getItem("current"));
    if (current && localStorage.getItem("autoLogin") !== "false") {
        select(current);
        connected();
    } else signing.value = true;
});
onUnmounted(() => {
    countdown.cancel();
    highlight();
    clearInterval(refreshTimer);
    document.removeEventListener("visibilitychange", stopHiddenCountdown);
    window.removeEventListener("keydown", key);
    window.removeEventListener("keyup", release);
    clearTimeout(hold);
});
</script>
<template>
    <Player v-if="playing" ref="player" v-bind="playing" @finish="finish" />
    <NextEpisodeScreen
        v-else-if="upcoming"
        class="next-screen"
        :episode="upcoming.episode"
        :series="upcoming.episode.series_preview?.title"
        :image="image(upcoming.episode.poster_url || detail?.backdrop_url)"
        :seconds="countdown.active.value ? countdown.remaining.value : null"
        :busy="false"
        @play="leaveNext(true)"
        @close="leaveNext(false)"
    />
    <main v-else-if="exit" class="welcome">
        <section class="box">
            <h2>{{ t("exit") }}</h2>
            <button type="button" @click="back">{{ t("back") }}</button><button type="button" @click="quit">
                {{ t("leave") }}
            </button>
        </section>
    </main>
    <Connect v-else-if="signing" ref="connection" @connected="connected" @back="back" />
    <Settings
        v-else-if="active && route.view === 'settings' && preferences && !failed && !loading"
        :initial="preferences"
        @close="back"
    />
    <main v-else-if="active" class="catalogue">
        <nav ref="sidebar" class="sidebar" :class="{ expanded: drawer }">
            <div class="logo"><Wordmark /></div>
            <button
                type="button"
                tabindex="-1"
                :class="{ selected: route.view === 'home' }"
                @click="go({ view: 'home' })"
            >
                <Icon name="home" />{{ t("home") }}
            </button>
            <button
                type="button"
                tabindex="-1"
                :class="{ selected: route.view === 'search' }"
                @click="go({ view: 'search' })"
            >
                <Icon name="search" />{{ t("search") }}
            </button>
            <button
                type="button"
                tabindex="-1"
                :class="{ selected: route.view === 'watchlist' }"
                @click="go({ view: 'watchlist' })"
            >
                <Icon name="bookmark" /><b v-if="arrivals">{{ arrivals }}</b
                >{{ t("watchlist") }}
            </button>
            <hr />
            <div class="libraries">
                <button
                    type="button"
                    v-for="l in libraries"
                    :key="l.id!"
                    tabindex="-1"
                    :class="{ selected: route.view === 'library' && route.id === l.id }"
                    @click="go({ view: 'library', id: l.id!, name: l.name })"
                >
                    <Icon
                        :name="
                            l.library_type === 'movie'
                                ? 'movie'
                                : l.library_type === 'tv_show'
                                  ? 'tv_show'
                                  : 'libraries'
                        "
                    />{{ l.name }}
                </button>
            </div>
            <button
                type="button"
                v-show="drawer"
                class="settings"
                tabindex="-1"
                @click="go({ view: 'settings' })"
            >
                <Icon name="settings" />{{ t("preferences.title") }}
            </button>
            <button
                type="button"
                v-show="drawer"
                tabindex="-1"
                @click="
                    closeMenu();
                    profile = true;
                "
            >
                <Icon name="settings" />{{ t("web.reader.profile") }}
            </button>
            <button
                type="button"
                v-show="drawer"
                tabindex="-1"
                @click="
                    drawer = false;
                    disconnect();
                "
            >
                <Icon name="logout" />{{ t("logout") }}
            </button>
            <button
                type="button"
                tabindex="-1"
                @click="
                    drawer = false;
                    if (!runtime.native) switchAccount();
                    else signing = true;
                "
            >
                <span>{{ active.username.slice(0, 2).toUpperCase() }}</span>{{ active.username }}
            </button>
        </nav>
        <div v-if="route.view === 'home' && rows.length" class="preview">
            <img v-if="preview?.backdrop_url" :src="image(preview.backdrop_url)" alt="" />
            <article v-if="highlighted">
                <h1>{{ highlighted.series_preview?.title || highlighted.title }}</h1>
                <small>{{ preview ? metadata(preview) : highlighted.year }}</small>
                <p>{{ preview?.overview }}</p>
            </article>
        </div>
        <div class="shelves">
            <section v-if="loading">{{ t("loading") }}</section>
            <section v-else-if="failed">
                <p class="error">{{ t("error") }}</p>
                <button type="button" @click="load()">{{ t("retry") }}</button>
            </section>
            <template v-else>
                <section v-if="actionError && !detail && !remote && !file" class="error">
                    {{ t("error") }}
                </section>
                <section v-if="partial">
                    <button type="button" @click="load()">{{ t("partial") }} {{ t("retry") }}</button>
                </section>
                <section v-if="alert" class="notice">
                    <b>{{ alert.title }}</b> {{ alert.message }}
                    <button type="button" @click="receipt(alert)">{{ t("web.community.ack") }}</button>
                </section>
                <section v-if="route.view === 'search'" class="search">
                    <input
                        v-model="query"
                        maxlength="200"
                        :placeholder="t('searchHint')"
                        @keydown.enter.prevent="page(0)"
                    />
                </section>
                <Toolbar
                    v-if="route.view === 'library' || route.view === 'watchlist'"
                    :name="route.name || t('watchlist')"
                    :library="route.view === 'library' ? route.id : undefined"
                    :query="route.params"
                    :kind="kind"
                    @apply="apply"
                />
                <section v-if="remote || person || route.view === 'media-detail'" class="hero">
                    <img class="backdrop" v-if="remote?.backdrop_url" :src="image(remote.backdrop_url)" alt="" />
                    <button type="button" class="return" @click="back">← {{ t("back") }}</button>
                    <div class="poster">
                        <img
                            v-if="remote?.poster_url || person?.portrait || file?.poster_url"
                            alt=""
                            :src="image(remote?.poster_url || person?.portrait || file?.poster_url)"
                        />
                    </div>
                    <article>
                        <h1>{{ remote?.title || person?.name || target?.title }}</h1>
                        <template v-if="remote && route.external"
                            ><small>{{
                                [remote.year, remote.age_rating, ...(remote.genres || []).map((g) => g.name)]
                                    .filter(Boolean)
                                    .join(" · ")
                            }}</small>
                            <p>{{ remote.overview }}</p>
                            <button
                                type="button"
                                @click="follow(route.external.kind, route.external.id, remote.in_watchlist)"
                            >
                                {{ t(remote.in_watchlist ? "web.watchlist.remove" : "web.watchlist.add") }}
                            </button></template
                        >
                        <template v-if="person"
                            ><small>{{
                                [person.birthday, person.deathday, person.birthplace].filter(Boolean).join(" · ")
                            }}</small>
                            <p>{{ person.biography }}</p></template
                        >
                        <template v-if="file && target"
                            ><button type="button" class="primary" @click="play()">
                                {{ t(target.position ? "resumeAction" : "watch") }}
                            </button>
                            <button type="button" v-if="target.position" @click="play(true)">
                                {{ t("again") }}
                            </button>
                            <button type="button" @click="update('watched')">
                                {{ t(file.watched ? "items.markUnwatched" : "items.markWatched") }}
                            </button>
                            <button type="button" @click="update('watchlist')">
                                {{ t(file.in_watchlist ? "web.watchlist.remove" : "web.watchlist.add") }}
                            </button></template
                        >
                        <FileTracks
                            v-if="file"
                            :file="file"
                            :video="videoChoice"
                            :audio="audioChoice"
                            :sub="subChoice"
                            @choose="tracks = $event"
                        />
                        <p v-if="actionError">{{ t("error") }}</p>
                    </article>
                </section>
                <section v-if="detail" class="hero" :class="{ series: detail.kind === 'series' }">
                    <img v-if="detail.backdrop_url" class="backdrop" :src="image(detail.backdrop_url)" alt="" />
                    <button type="button" class="return" @click="back">← {{ t("back") }}</button>
                    <div class="poster">
                        <img
                            v-if="detail.poster_url || detail.series_preview?.poster_url"
                            :src="image(detail.poster_url || detail.series_preview?.poster_url)"
                            alt=""
                        />
                        <b v-else>{{ label(detail) }}</b>
                        <i v-if="progress(detail)" :style="{ width: progress(detail) + '%' }" />
                    </div>
                    <article>
                        <h1>{{ label(detail) }}</h1>
                        <small>{{ metadata(detail) }}</small>
                        <div class="rating" v-if="!detail.remote && detail.kind !== 'collection'">
                            <span v-if="detail.tmdb_score"
                                ><img class="tmdb" :src="runtime.tmdb" alt="TMDB" />
                                {{ Math.round(detail.tmdb_score * 10) }} % </span
                            >
                            <button
                                type="button"
                                v-for="n in 5"
                                :key="n"
                                :aria-label="t('rate', { n })"
                                @click="update('rating', n)"
                            >
                                {{ n <= (detail.my_rating || 0) ? "★" : "☆" }}
                            </button>
                        </div>
                        <div class="actions">
                            <button type="button" v-if="target" class="primary" @click="play()">
                                ▶ {{
                                    target.position
                                        ? t("resumeAction") + " " + formatTime(target.position)
                                        : target.id !== detail.id
                                          ? t("continueAction")
                                          : t("watch")
                                }}
                            </button>
                            <button
                                type="button"
                                v-if="target?.position"
                                :aria-label="t('again')"
                                @click="play(true)"
                            >
                                ↺
                            </button>
                            <button
                                type="button"
                                v-if="detail.playable_file_id && detail.kind !== 'series'"
                                :aria-label="t('watchlist')"
                                :aria-pressed="detail.in_watchlist"
                                @click="update('watchlist')"
                            >
                                {{ detail.in_watchlist ? "−" : "＋" }}
                            </button>
                            <button
                                type="button"
                                v-if="!detail.remote && (detail.kind === 'movie' || detail.kind === 'episode')"
                                :aria-label="t('watched')"
                                :aria-pressed="detail.watched"
                                @click="update('watched')"
                            >
                                <Icon name="check" />
                            </button>
                            <button
                                type="button"
                                v-if="
                                    detail.kind === 'series' &&
                                    (detail.followed_tmdb_id || detail.provider_ids?.tmdb)
                                "
                                @click="
                                    follow(
                                        'series',
                                        Number(detail.followed_tmdb_id || detail.provider_ids?.tmdb),
                                        detail.in_watchlist,
                                    )
                                "
                            >
                                {{ detail.in_watchlist ? "−" : "＋" }}
                            </button>
                            <button
                                type="button"
                                v-if="!['movie', 'episode'].includes(detail.kind)"
                                :aria-label="t('items.watchActions')"
                                @click="bulk = detail.id"
                            >
                                <Icon name="check" />
                            </button>
                            <button
                                type="button"
                                v-if="!detail.remote && detail.kind !== 'collection'"
                                :aria-label="t('web.community.report')"
                                @click="report = true"
                            >
                                <Icon name="issues" />
                            </button>
                        </div>
                        <small v-if="status">{{ status }}</small><small
                            v-else-if="!target && detail.availability !== 'available'"
                            >{{ t("items.availability." + detail.availability) }}</small
                        >
                        <p v-if="actionError" class="error">{{ t("error") }}</p>
                        <p>{{ detail.overview }}</p>
                        <template v-if="target && target.id !== detail.id"
                            ><h3>{{ t("next") }}</h3>
                            <p>{{ target.title }}</p></template
                        >
                        <FileTracks
                            v-if="file"
                            :file="file"
                            :video="videoChoice"
                            :audio="audioChoice"
                            :sub="subChoice"
                            @choose="tracks = $event"
                        /><small v-if="cast">{{ t("cast") }} · {{ cast }}</small>
                    </article>
                </section>
                <section v-if="detail?.kind === 'series' && (seasons.length || route.seasonPage)" class="tools">
                    <button
                        v-if="route.seasonPage"
                        type="button"
                        @click="season(undefined, route.seasonPage - 1)"
                    >
                        {{ t("prev") }}
                    </button>
                    <button v-if="detail.episode_layout === 'mixed'" type="button" @click="season(0)">
                        {{ t("items.directEpisodes") }}
                    </button>
                    <button
                        v-for="s in seasons"
                        :key="s.id"
                        type="button"
                        :class="{ selected: s.id === route.season }"
                        @click="season(s.id)"
                        @contextmenu.prevent="bulk = s.id"
                    >
                        {{ s.title }}
                    </button>
                    <button
                        v-if="moreSeasons"
                        type="button"
                        @click="season(undefined, (route.seasonPage || 0) + 1)"
                    >
                        {{ t("more") }}
                    </button>
                    <button type="button" v-if="route.season" @click="bulk = route.season">
                        {{ t("items.seasonActions") }}
                    </button>
                </section>
                <section v-for="(row, i) in rows" :key="i">
                    <h2>
                        <button type="button" class="heading" v-if="row.browse || row.saved" @click="browse(row)">
                            {{ row.name }} ›</button
                        ><template v-else>{{ row.name }}</template>
                    </h2>
                    <div
                        :class="
                            route.view === 'home' || row.browse
                                ? 'rail'
                                : detail && row.name === t('episodes')
                                  ? 'grid episodes'
                                  : 'grid'
                        "
                    >
                        <button
                            type="button"
                            v-for="card in row.items"
                            :key="('kind' in card ? 'item' : 'file') + card.id"
                            :data-focus="i + ('kind' in card ? 'item' : 'file') + card.id"
                            :data-local="itemId(card) && !('kind' in card && card.remote) ? 'true' : undefined"
                            :aria-pressed="selection.length ? selection.includes(itemId(card) || 0) : undefined"
                            @contextmenu.prevent="menuFor(card)"
                            class="card"
                            @focus="highlight(card)"
                            @click="openCard(card)"
                        >
                            <div class="poster">
                                <img
                                    v-if="
                                        (detail ? card.poster_url : card.series_preview?.poster_url) ||
                                        card.poster_url
                                    "
                                    loading="lazy"
                                    alt=""
                                    :src="
                                        image(
                                            (detail ? card.poster_url : card.series_preview?.poster_url) ||
                                                card.poster_url,
                                        )
                                    "
                                />
                                <b v-else>{{ label(card) }}</b>
                                <strong v-if="card.watched">✓</strong>
                                <i v-if="progress(card)" :style="{ width: progress(card) + '%' }"></i>
                            </div>
                            <span>{{ (!detail && card.series_preview?.title) || label(card) }}</span><small
                                v-if="route.view === 'search' && 'kind' in card"
                                class="search-meta"
                                >{{ t("items.kind." + card.kind) }} · {{ card.year }}
                                <template v-if="card.tmdb_score">
                                    · <img class="tmdb" :src="runtime.tmdb" alt="TMDB" />
                                    {{ Math.round(card.tmdb_score * 10) }}%</template
                                ></small
                            >
                            <small v-else>{{ caption(card, row.name === t("resume")) }}</small>
                        </button>
                    </div>
                </section>
                <section v-if="credits?.length">
                    <h2>{{ t("cast") }}</h2>
                    <div class="rail">
                        <button
                            type="button"
                            v-for="c in credits"
                            :key="String(c.id) + c.name"
                            @click="external({ kind: 'person', id: Number(c.id), title: String(c.name) })"
                        >
                            {{ c.name }}
                        </button>
                    </div>
                </section>
                <section v-for="group in groups" :key="group.name">
                    <h2>{{ group.name }}</h2>
                    <div class="grid">
                        <button
                            type="button"
                            v-for="e in group.list"
                            :key="e.kind + e.id"
                            class="card external"
                            :data-focus="e.kind + e.id"
                            :data-local="route.view === 'watchlist' ? 'saved' : undefined"
                            @contextmenu.prevent="ifSaved(e)"
                            @click="external(e)"
                        >
                            <div class="poster">
                                <img v-if="e.poster" alt="" :src="image(e.poster)" /><b v-else>{{ e.title }}</b>
                            </div>
                            <span>{{ e.title }}</span><small>{{
                                [e.year, ...(e.roles || [])].filter(Boolean).join(" · ")
                            }}</small>
                        </button>
                    </div>
                </section>
                <section v-if="offline || pending || remoteMore">
                    <p v-if="offline">{{ t("web.reader.offline") }}</p>
                    <button
                        type="button"
                        v-if="route.view === 'search'"
                        :disabled="pending"
                        @click="discover(revision, (route.remotePage || 0) + 1)"
                    >
                        {{ t(pending ? "loading" : offline ? "retry" : "web.reader.more") }}
                    </button>
                </section>
                <section
                    v-if="
                        !offline &&
                        !rows.length &&
                        !detail &&
                        !extras.length &&
                        !remote &&
                        !person &&
                        !file &&
                        !pending &&
                        (route.view !== 'search' || route.q)
                    "
                >
                    {{ t("empty") }}
                </section>
                <section v-if="more || route.page">
                    <button type="button" v-if="route.page" @click="page(route.page - 1)">
                        {{ t("prev") }}</button><button
                        type="button"
                        v-if="more"
                        @click="page((route.page || 0) + 1)"
                    >
                        {{ t("more") }}
                    </button>
                </section>
            </template>
        </div>
        <button type="button" class="selection" v-if="selection.length" @click="bulk = -1">
            {{ t("web.selection.count", { count: selection.length }) }} · {{ t("web.selection.actions") }}
        </button>
        <Panel
            v-if="retryNext"
            @close="
                retryNext = undefined;
                load();
            "
            ><p>{{ t("items.continuationFailed") }}</p>
            <button
                type="button"
                @click="
                    playing = retryNext;
                    retryNext = undefined;
                    finish(true);
                "
            >
                {{ t("retry") }}
            </button></Panel
        >
        <Panel v-if="removeSaved" @close="removeSaved = undefined"
            ><h2>{{ removeSaved.title }}</h2>
            <button type="button" @click="removeTitle(removeSaved)">
                {{ t("web.watchlist.remove") }}
            </button></Panel
        >
        <Panel v-if="context" @close="context = undefined">
            <h2>{{ label(context) }}</h2>
            <button type="button" v-if="itemId(context)" @click="toggle(itemId(context)!)">
                {{ t("web.selection.select", { title: label(context) }) }}
            </button>
            <button
                type="button"
                @click="
                    selection = Array.from(
                        new Set(
                            rows.flatMap((r) =>
                                r.items
                                    .filter((c) => !('kind' in c && c.remote))
                                    .map((c) => itemId(c) || 0)
                                    .filter(Boolean),
                            ),
                        ),
                    ).slice(0, 100);
                    context = undefined;
                "
            >
                {{ t("web.selection.loaded") }}
            </button>
            <button
                type="button"
                v-if="selection.length"
                @click="
                    context = undefined;
                    bulk = -1;
                "
            >
                {{ t("web.selection.actions") }}
            </button>
            <button
                type="button"
                v-if="itemId(context)"
                @click="
                    selection = [itemId(context)!];
                    context = undefined;
                    bulk = -1;
                "
            >
                {{ t("items.watchActions") }}
            </button>
        </Panel>
        <Bulk
            v-if="bulk"
            :container="bulk > 0 ? bulk : undefined"
            :ids="selection"
            @close="bulk = undefined"
            @refresh="load()"
        />
        <Profile
            v-if="profile"
            @close="
                profile = false;
                refreshIndicators();
                save();
                load();
            "
            @open="
                profile = false;
                go({ view: 'item-detail', id: $event });
            "
        />
        <Panel v-if="tracks && file" @close="tracks = undefined"
            ><h2>{{ t(tracks) }}</h2>
            <button
                type="button"
                v-if="tracks === 'subs'"
                @click="
                    subChoice = -1;
                    tracks = undefined;
                "
            >
                {{ t("off") }}
            </button>
            <button
                type="button"
                v-for="a in tracks === 'video'
                    ? file.video_tracks
                    : tracks === 'audio'
                      ? file.audio_tracks
                      : file.subtitle_tracks"
                :key="a.stream_index"
                @click="
                    tracks === 'video'
                        ? (videoChoice = a.stream_index)
                        : tracks === 'audio'
                          ? (audioChoice = a.stream_index)
                          : (subChoice = a.stream_index);
                    tracks = undefined;
                "
            >
                {{
                    [
                        a.stream_index,
                        "language" in a ? a.language : undefined,
                        "title" in a ? a.title : undefined,
                        a.codec,
                    ]
                        .filter((x) => x != null)
                        .join(" · ")
                }}
            </button>
        </Panel>
        <Community
            v-if="report && detail"
            :item="detail.id"
            :container="!['movie', 'episode'].includes(detail.kind)"
            @close="report = false"
        />
    </main>
</template>
