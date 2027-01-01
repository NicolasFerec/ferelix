// Chromium 85 lacks the AbortSignal helpers used by the common client.
if (!AbortSignal.prototype.throwIfAborted)
    AbortSignal.prototype.throwIfAborted = function () {
        if (this.aborted) throw new DOMException("Aborted", "AbortError");
    };
if (!AbortSignal.timeout)
    AbortSignal.timeout = (ms: number) => {
        const controller = new AbortController();
        setTimeout(() => controller.abort(), ms);
        return controller.signal;
    };
if (!AbortSignal.any)
    AbortSignal.any = (signals: AbortSignal[]) => {
        const controller = new AbortController();
        const stop = () => {
            controller.abort();
            for (const signal of signals) signal.removeEventListener("abort", stop);
        };
        for (const signal of signals) {
            if (signal.aborted) {
                stop();
                break;
            }
            signal.addEventListener("abort", stop, { once: true });
        }
        return controller.signal;
    };
