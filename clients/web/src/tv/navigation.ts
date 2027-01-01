import { nextTick } from "vue";
import { runtime } from "./runtime";

export const controls = () =>
    Array.from(
        (document.querySelector("dialog[open]") || document).querySelectorAll<HTMLElement>(
            "button:enabled,input:enabled,select:enabled",
        ),
    ).filter((el) => el.tabIndex >= 0 && el.getClientRects().length);
export function focus(el?: HTMLElement) {
    el?.focus({ preventScroll: true });
    el?.scrollIntoView({ block: "nearest", inline: "nearest" });
}
export async function restore(index = 0) {
    await nextTick();
    const all = controls();
    focus(all[index] || all[0]);
}
export function move(key: string) {
    const all = controls();
    const current = document.activeElement as HTMLElement;
    if (!all.includes(current)) {
        focus(all[0]);
        return;
    }
    const a = current.getBoundingClientRect();
    const vertical = key === "ArrowUp" || key === "ArrowDown";
    const sign = key === "ArrowLeft" || key === "ArrowUp" ? -1 : 1;
    let best = Infinity,
        target: HTMLElement | undefined;
    for (const el of all) {
        if (key === "ArrowDown" && current.matches(".card") && el.matches(".heading")) continue;
        const b = el.getBoundingClientRect();
        const dx = (b.left + b.right - a.left - a.right) / 2;
        const dy = (b.top + b.bottom - a.top - a.bottom) / 2;
        const forward = sign * (vertical ? dy : dx);
        const cross = Math.abs(vertical ? dx : dy);
        if (forward < 1 || (!vertical && cross >= Math.min(a.height, b.height) / 2)) continue;
        if (vertical && forward < Math.min(a.height, b.height) / 2) continue;
        const score = forward + cross * 0.55;
        if (score < best) {
            best = score;
            target = el;
        }
    }
    focus(target);
    return target;
}
export function keyName(e: KeyboardEvent) {
    return runtime.key(e);
}
