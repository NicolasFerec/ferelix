import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, expect, it, vi } from "vitest";
import { type JobExecution, jobs } from "@/api/client";
import JobsPanel from "@/components/JobsPanel.vue";

vi.mock("@/api/client", () => ({ jobs: { getJobs: vi.fn(), getJobHistory: vi.fn() } }));

afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
    vi.resetAllMocks();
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

it("replaces repeated executions on refresh and keeps older pages anchored", async () => {
    vi.useFakeTimers();
    vi.spyOn(document, "hidden", "get").mockReturnValue(false);
    vi.mocked(jobs.getJobs).mockResolvedValue([]);
    vi.mocked(jobs.getJobHistory)
        .mockResolvedValueOnce(runs(25, 21))
        .mockResolvedValueOnce(runs(26, 21))
        .mockResolvedValueOnce(runs(6, 6))
        .mockResolvedValueOnce(runs(27, 21));
    const view = mount(JobsPanel);
    await flushPromises();
    expect(view.findAll("tbody tr")).toHaveLength(20);
    await vi.advanceTimersByTimeAsync(10000);
    expect(view.findAll("tbody tr")).toHaveLength(20);
    expect(view.get("tbody tr").text()).toContain("26s");
    await view.get("nav button:last-child").trigger("click");
    await flushPromises();
    expect(jobs.getJobHistory).toHaveBeenLastCalledWith(7, 21, expect.any(AbortSignal));
    expect(view.findAll("tbody tr")).toHaveLength(6);
    await vi.advanceTimersByTimeAsync(10000);
    expect(jobs.getJobHistory).toHaveBeenCalledTimes(3);
    await view.get("nav button:first-child").trigger("click");
    await flushPromises();
    expect(view.get("tbody tr").text()).toContain("27s");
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
