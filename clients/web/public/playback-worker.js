// Keep the native video request open across a short server outage. No media or
// credentials are stored. The browser still owns seeking and buffer eviction.
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));
self.addEventListener("fetch", (event) => {
    const request = event.request;
    if (request.method !== "GET" || request.destination !== "video") return;
    const url = new URL(request.url);
    if (
        url.origin !== self.location.origin ||
        !/^\/api\/v1\/stream\/\d+$/.test(url.pathname) ||
        !url.searchParams.has("session_id") ||
        !url.searchParams.has("media_token")
    )
        return;
    event.respondWith(streamVideo(request));
});

function rangeOf(response) {
    const match = /^bytes (\d+)-(\d+)\/(\d+)$/.exec(response.headers.get("Content-Range"));
    return match && { start: Number(match[1]), end: Number(match[2]), size: Number(match[3]) };
}

async function streamVideo(request) {
    const abort = new AbortController();
    const signal = AbortSignal.any([request.signal, abort.signal]);
    const response = await fetch(request, { signal });
    const range = rangeOf(response);
    if (response.status !== 206 || !range || !response.body || response.headers.has("Content-Encoding"))
        return response;
    const etag = response.headers.get("ETag");
    let offset = range.start;
    let reader = response.body.getReader();
    async function resumeAndRead() {
        const headers = new Headers(request.headers);
        headers.set("Range", `bytes=${offset}-${range.end}`);
        for (let attempt = 1; attempt <= 32; attempt++) {
            signal.throwIfAborted();
            await new Promise((resolve) => setTimeout(resolve, Math.min(500 * attempt, 2000)));
            const next = await fetch(request.url, { headers, signal, redirect: "error", cache: "no-store" }).catch(
                () => null,
            );
            if (!next) continue;
            const part = rangeOf(next);
            if (
                next.status === 206 &&
                part?.start === offset &&
                part.end === range.end &&
                part.size === range.size &&
                next.headers.get("ETag") === etag &&
                !next.headers.has("Content-Encoding") &&
                next.body
            ) {
                reader = next.body.getReader();
                const first = await reader.read().catch(() => null);
                if (first && !first.done && first.value.byteLength) return first;
                await reader.cancel().catch(() => {});
                continue;
            }
            await next.body?.cancel();
            if (next.status < 500 && next.status !== 408 && next.status !== 429) break;
        }
        throw new Error("Cannot resume video range");
    }
    const body = new ReadableStream({
        async pull(controller) {
            if (offset > range.end) {
                controller.close();
                return;
            }
            let chunk = await reader.read().catch(() => null);
            if (!chunk || chunk.done) {
                chunk = await resumeAndRead();
            }
            offset += chunk.value.byteLength;
            controller.enqueue(chunk.value);
        },
        cancel() {
            abort.abort();
            return reader.cancel();
        },
    });
    return new Response(body, { status: 206, headers: response.headers });
}
