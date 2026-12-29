import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";
import { expect, it, vi } from "vitest";

function runWorker(fetch: typeof globalThis.fetch) {
    const origin = "https://example.test";
    let handle: (event: object) => void;
    runInNewContext(readFileSync("public/playback-worker.js", "utf8"), {
        self: {
            location: { origin },
            addEventListener(name: string, handler: typeof handle) {
                if (name === "fetch") handle = handler;
            },
        },
        URL,
        AbortController,
        AbortSignal,
        ReadableStream,
        Headers,
        Response,
        fetch,
        setTimeout: (callback: () => void) => callback(),
    });
    let result: Promise<Response>;
    handle({
        request: {
            url: `${origin}/api/v1/stream/1?session_id=test&media_token=test`,
            method: "GET",
            destination: "video",
            signal: new AbortController().signal,
        },
        respondWith(response: Promise<Response>) {
            result = response;
        },
    });
    return result;
}

function partial(body: string, start: number, etag = "original") {
    return new Response(body, {
        status: 206,
        headers: { "Content-Range": `bytes ${start}-9/10`, ETag: etag },
    });
}

it("resumes a truncated request from the first unread byte after a temporary outage", async () => {
    const fetch = vi
        .fn()
        .mockResolvedValueOnce(partial("345", 3))
        .mockResolvedValueOnce(new Response(null, { status: 503 }))
        .mockResolvedValueOnce(partial("6789", 6));
    const response = await runWorker(fetch);
    expect(await response.text()).toBe("3456789");
    expect(fetch.mock.calls[2][1].headers.get("Range")).toBe("bytes=6-9");
});

it.each([partial("6789", 6, "replacement"), partial("56789", 5), new Response(null, { status: 401 })])(
    "never appends a different file, incorrect range or revoked response",
    async (next) => {
        const fetch = vi.fn().mockResolvedValueOnce(partial("345", 3)).mockResolvedValueOnce(next);
        const response = await runWorker(fetch);
        await expect(response.text()).rejects.toThrow("Cannot resume video range");
        expect(fetch).toHaveBeenCalledTimes(2);
    },
);

it("retries at the same offset when resumed responses fail before delivering bytes", async () => {
    const broken = new ReadableStream({
        start(controller) {
            controller.error(new Error("disconnected"));
        },
    });
    const fetch = vi
        .fn()
        .mockResolvedValueOnce(partial("345", 3))
        .mockResolvedValueOnce(new Response(broken, { status: 206, headers: partial("", 6).headers }))
        .mockResolvedValueOnce(partial("", 6))
        .mockResolvedValueOnce(partial("6789", 6));
    expect(await (await runWorker(fetch)).text()).toBe("3456789");
    expect(fetch.mock.calls.slice(1).map(([, options]) => options.headers.get("Range"))).toEqual(
        Array(3).fill("bytes=6-9"),
    );
});

it("limits retries when each resumed body is empty", async () => {
    const fetch = vi.fn(async () => partial("", 6)).mockResolvedValueOnce(partial("345", 3));
    await expect((await runWorker(fetch)).text()).rejects.toThrow("Cannot resume video range");
    expect(fetch).toHaveBeenCalledTimes(33);
});
