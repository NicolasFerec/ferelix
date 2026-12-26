import { flushPromises, mount, RouterLinkStub } from "@vue/test-utils";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { type JobExecution, jobs, segmentsApi } from "@/api/client";
import JobsPanel from "@/components/JobsPanel.vue";
import en from "@/i18n/locales/en.json";
import fr from "@/i18n/locales/fr.json";

vi.mock("@/api/client", () => ({
    jobs: { getJobs: vi.fn(), getJobHistory: vi.fn() },
    segmentsApi: { status: vi.fn(), control: vi.fn() },
}));

beforeEach(() => {
    vi.mocked(segmentsApi.status).mockResolvedValue(undefined as never);
});

afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
    vi.resetAllMocks();
    vi.unstubAllGlobals();
});

function runs(latest: number, count: number): JobExecution[] {
    return Array.from({ length: count }, (_, i) => ({
        execution_id: latest - i,
        job_id: "scan",
        job_name: "Scan",
        started_at: new Date().toISOString(),
        job_type: "scheduled",
        status: "completed",
        duration_seconds: latest - i,
    }));
}

it.each([
    [fr, "Déclencheur"],
    [en, "Trigger"],
] as const)("translates the trigger heading separately from the library type ($1)", (messages, label) => {
    expect(messages.jobs.triggerLabel).toBe(label);
    expect(messages.libraries.typeLabel).toBe("Type");
});

it("shows the live countdown today, a date tomorrow and the configured cadence on each card", async () => {
    vi.useFakeTimers();
    vi.spyOn(document, "hidden", "get").mockReturnValue(false);
    const now = new Date(2026, 11, 17, 23, 45);
    vi.setSystemTime(now);
    const base = { name_key: "", status: "pending", running_since: null, last_run_time: null };
    vi.mocked(jobs.getJobs).mockResolvedValue([
        {
            ...base,
            id: "scan",
            name: "Scan",
            interval_seconds: 5400,
            next_run_time: new Date(now.getTime() + 600000).toISOString(),
        },
        {
            ...base,
            id: "cleanup",
            name: "Cleanup",
            daily_run_time: new Date(2026, 11, 18, 3, 0).toISOString(),
            next_run_time: new Date(2026, 11, 18, 0, 1).toISOString(),
        },
    ]);
    vi.mocked(jobs.getJobHistory).mockResolvedValue([]);
    const view = mount(JobsPanel);
    await flushPromises();
    const [scan, cleanup] = view.findAll("article");
    expect(scan.get("time").text()).toBe("in 10m");
    expect(scan.get("time").attributes("title")).toContain("23:55");
    expect(scan.text()).toContain("Every 1h 30m");
    expect(cleanup.get("time").text()).toContain("Dec 18");
    expect(cleanup.text()).toContain("Every day at 3:00");
    await vi.advanceTimersByTimeAsync(60000);
    expect(scan.get("time").text()).toBe("in 9m");
    view.unmount();
    expect(vi.getTimerCount()).toBe(0);
});

it("uses natural French frequency labels for scheduled jobs", async () => {
    const base = { name_key: "", status: "pending", running_since: null, last_run_time: null, next_run_time: null };
    vi.mocked(jobs.getJobs).mockResolvedValue([
        ...[60, 300, 3600, 7200].map((seconds) => ({
            ...base,
            id: String(seconds),
            name: "Scan",
            interval_seconds: seconds,
        })),
        { ...base, id: "maintenance", name: "Maintenance", daily_run_time: new Date(2026, 11, 18, 3, 0).toISOString() },
    ]);
    vi.mocked(jobs.getJobHistory).mockResolvedValue([]);
    const view = mount(JobsPanel);
    const previous = view.vm.$i18n.locale;
    try {
        view.vm.$i18n.locale = "fr";
        await flushPromises();
        expect(view.findAll("article dd:last-child").map((item) => item.text())).toEqual([
            "Toutes les minutes",
            "Toutes les 5 minutes",
            "Toutes les heures",
            "Toutes les 2h",
            "Tous les jours à 3h00",
        ]);
    } finally {
        view.vm.$i18n.locale = previous;
        view.unmount();
    }
});

it("reuses each scheduled job icon in history, including individual library scans", async () => {
    const ids = ["library_scanner", "metadata_catalogue", "transcode_cleanup", "database_maintenance"];
    vi.mocked(jobs.getJobs).mockResolvedValue(
        ids.map((id) => ({
            id,
            name: id,
            name_key: "",
            status: "pending",
            running_since: null,
            last_run_time: null,
            next_run_time: null,
        })),
    );
    vi.mocked(jobs.getJobHistory).mockResolvedValue(
        runs(5, 5).map((run, i) => ({ ...run, job_id: ids[i] ?? "scan_library_12_345" })),
    );
    const view = mount(JobsPanel, { global: { stubs: { RouterLink: RouterLinkStub } } });
    await flushPromises();
    expect(view.findAllComponents(RouterLinkStub).map((link) => link.props("to"))).toEqual([
        "/dashboard/settings#library_scan_interval_minutes",
        "/dashboard/settings#cleanup_schedule_hour",
    ]);
    const icons = view.findAll("article h4 svg path").map((path) => path.attributes("d"));
    expect(new Set(icons).size).toBe(4);
    expect(view.findAll("li svg path").map((path) => path.attributes("d"))).toEqual([...icons, icons[0]]);
    view.unmount();
});

it("shows subsecond execution times in milliseconds", async () => {
    vi.mocked(jobs.getJobs).mockResolvedValue([]);
    const durations = [0, 0.0003, 0.2, 0.9988, 1, null];
    vi.mocked(jobs.getJobHistory).mockResolvedValue(
        runs(6, 6).map((run, i) => ({ ...run, duration_seconds: durations[i] })),
    );
    const view = mount(JobsPanel);
    await flushPromises();
    expect(view.findAll(".history-duration").map((item) => item.text())).toEqual([
        "0 ms",
        "< 1 ms",
        "200 ms",
        "999 ms",
        "1s",
        "-",
    ]);
    view.unmount();
});

it("appends older executions on scroll and keeps the loaded history fresh without duplicates", async () => {
    vi.useFakeTimers();
    vi.spyOn(document, "hidden", "get").mockReturnValue(false);
    let intersect!: () => void;
    const disconnect = vi.fn();
    vi.stubGlobal(
        "IntersectionObserver",
        class {
            constructor(callback: IntersectionObserverCallback) {
                intersect = () =>
                    callback(
                        [{ isIntersecting: true } as IntersectionObserverEntry],
                        this as unknown as IntersectionObserver,
                    );
            }
            observe() {}
            disconnect = disconnect;
        },
    );
    vi.mocked(jobs.getJobs).mockResolvedValue([]);
    vi.mocked(jobs.getJobHistory)
        .mockResolvedValueOnce(runs(25, 21))
        .mockResolvedValueOnce(runs(26, 21))
        .mockResolvedValueOnce(runs(6, 6))
        .mockResolvedValueOnce(runs(27, 27))
        .mockResolvedValueOnce(runs(1, 1));
    const view = mount(JobsPanel);
    await flushPromises();
    expect(view.findAll(".history-header span").map((label) => label.text())).toEqual([
        "jobs.name",
        "jobs.statusLabel",
        "jobs.startedAt",
        "jobs.duration",
        "jobs.triggerLabel",
    ]);
    expect(view.findAll("li")).toHaveLength(20);
    expect(view.find("nav").exists()).toBe(false);
    await vi.advanceTimersByTimeAsync(10000);
    expect(view.get("li").text()).toContain("26s");
    intersect();
    intersect();
    await flushPromises();
    expect(jobs.getJobHistory).toHaveBeenCalledTimes(3);
    expect(jobs.getJobHistory).toHaveBeenLastCalledWith(7, 21, expect.any(AbortSignal));
    expect(view.findAll("li")).toHaveLength(26);
    expect(disconnect).toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(10000);
    expect(jobs.getJobHistory).toHaveBeenLastCalledWith(undefined, 41, expect.any(AbortSignal));
    expect(view.get("li").text()).toContain("27s");
    expect(view.findAll("li")).toHaveLength(27);
    await vi.advanceTimersByTimeAsync(10000);
    expect(view.findAll("li")).toHaveLength(1);
    view.unmount();
    expect(vi.getTimerCount()).toBe(0);
});

it("does not overlap slow requests and aborts on unmount", async () => {
    vi.useFakeTimers();
    vi.mocked(jobs.getJobs).mockResolvedValue([]);
    vi.mocked(jobs.getJobHistory).mockReturnValue(new Promise(() => {}));
    const view = mount(JobsPanel);
    await vi.advanceTimersByTimeAsync(12000);
    expect(jobs.getJobHistory).toHaveBeenCalledTimes(1);
    view.unmount();
    expect(vi.mocked(jobs.getJobHistory).mock.calls[0][2]?.aborted).toBe(true);
});

it("pauses active polling while hidden and refreshes on return", async () => {
    vi.useFakeTimers();
    const hidden = vi.spyOn(document, "hidden", "get").mockReturnValue(false);
    vi.mocked(jobs.getJobs).mockResolvedValue([]);
    vi.mocked(jobs.getJobHistory).mockResolvedValue([{ ...runs(1, 1)[0], status: "running" }]);
    const view = mount(JobsPanel);
    await flushPromises();
    await vi.advanceTimersByTimeAsync(2000);
    expect(jobs.getJobHistory).toHaveBeenCalledTimes(2);
    hidden.mockReturnValue(true);
    document.dispatchEvent(new Event("visibilitychange"));
    await vi.advanceTimersByTimeAsync(30000);
    expect(jobs.getJobHistory).toHaveBeenCalledTimes(2);
    hidden.mockReturnValue(false);
    document.dispatchEvent(new Event("visibilitychange"));
    await flushPromises();
    expect(jobs.getJobHistory).toHaveBeenCalledTimes(3);
    view.unmount();
});

it("tracks the detection queue beside scheduled jobs without submitting settings", async () => {
    vi.mocked(jobs.getJobs).mockResolvedValue([]);
    vi.mocked(jobs.getJobHistory).mockResolvedValue([
        { ...runs(1, 1)[0], job_id: "segments", job_type: "background", status: "running" },
    ]);
    vi.mocked(segmentsApi.status).mockResolvedValue({
        devices: ["GPU"],
        tasks: {
            intro: { enabled: true, paused: false, devices: ["CPU"], done: 8, errors: 1, pending: 3, found: 5 },
            credits: { enabled: true, paused: true, devices: [], done: 2, errors: 0, pending: 5, found: 1 },
        },
    } as never);
    const view = mount(JobsPanel, { global: { stubs: { RouterLink: RouterLinkStub } } });
    try {
        await flushPromises();
        const card = view.get("#segments");
        expect(card.get("progress").attributes("value")).toBe("9");
        expect(card.get("progress").attributes("max")).toBe("12");
        expect(card.text()).toContain("CPU");
        const credits = view.get("#segment-credits");
        expect(credits.get("progress").attributes("max")).toBe("7");
        expect(view.find(".history-entry button").exists()).toBe(false);
        await card.get("fieldset button").trigger("click");
        await flushPromises();
        expect(segmentsApi.control).toHaveBeenCalledWith("pause", "intro");
        expect(segmentsApi.status).toHaveBeenCalledTimes(2);
        vi.spyOn(window, "confirm").mockReturnValue(false);
        await card.get("fieldset button:last-child").trigger("click");
        expect(segmentsApi.control).toHaveBeenCalledOnce();
        await credits.get("fieldset button").trigger("click");
        expect(segmentsApi.control).toHaveBeenLastCalledWith("resume", "credits");
    } finally {
        view.unmount();
    }
});
