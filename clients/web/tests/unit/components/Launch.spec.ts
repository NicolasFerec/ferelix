import { afterEach, expect, it, vi } from "vitest";
import { showLaunch } from "@/tv/launch";

afterEach(() => {
    vi.useRealTimers();
    document.getElementById("launch")?.remove();
});

function confirm() {
    return window.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", cancelable: true }));
}

it("reuses the packaged logo, then releases input immediately without animations", async () => {
    document.body.insertAdjacentHTML("beforeend", '<div id="launch"><img alt="Ferelix" /></div>');
    const ready = showLaunch("logo.svg");
    expect(document.querySelectorAll("#launch")).toHaveLength(1);
    expect(confirm()).toBe(false);
    await ready();
    expect(document.getElementById("launch")).toBeNull();
    expect(confirm()).toBe(true);
});

it("releases the cover on a stalled server and ignores late completion", async () => {
    vi.useFakeTimers();
    const ready = showLaunch("logo.svg");
    expect(confirm()).toBe(false);
    await vi.advanceTimersByTimeAsync(8100);
    expect(confirm()).toBe(true);
    expect(document.getElementById("launch")).toBeNull();
    await ready();
    expect(document.getElementById("launch")).toBeNull();
});
