import type { Notice } from "@/api/client";
export function reminder(n: Notice, time: number, accountId: string) {
    if (!n.reminder || (n.expires != null && n.expires <= time) || time < n.starts) return;
    const minutes = n.maintenance ? (n.maintenance - time) / 60000 : null;
    const step = minutes === null ? 0 : minutes <= 0 ? undefined : [2, 10, 30].find((value) => minutes <= value);
    if (step === undefined) return;
    return `ferelix-notice-${accountId}-${n.id}-${n.revision}-${step}`;
}
