import { computed, type Ref, ref, watch } from "vue";

/** Keep partial rows buffered until the next batch or the end of the feed. */
export function useInfiniteGrid<T>(
    source: Readonly<Ref<T[]>>,
    more: Readonly<Ref<boolean>>,
    load: () => Promise<void>,
    root?: Ref<HTMLElement | undefined>,
) {
    const grid = ref<HTMLElement>();
    const sentinel = ref<HTMLElement>();
    const columns = ref(1);
    const visible = computed(() => {
        const cards = source.value;
        const remainder = cards.length % columns.value;
        return more.value && remainder ? cards.slice(0, -remainder) : cards;
    });
    watch(
        grid,
        (element, _, cleanup) => {
            if (!element) return;
            function measure() {
                if (!element) return;
                const tracks = getComputedStyle(element).gridTemplateColumns;
                if (tracks && tracks !== "none") columns.value = tracks.trim().split(/\s+/).length;
            }
            measure();
            const observer = new ResizeObserver(measure);
            observer.observe(element);
            window.addEventListener("resize", measure);
            cleanup(() => {
                window.removeEventListener("resize", measure);
                observer.disconnect();
            });
        },
        { flush: "sync" },
    );
    watch(
        sentinel,
        (target, _, cleanup) => {
            if (!target || !("IntersectionObserver" in window)) return;
            const observer = new IntersectionObserver(
                (entries) => {
                    if (target === sentinel.value && entries.some((entry) => entry.isIntersecting)) void load();
                },
                { root: root?.value, rootMargin: "0px 0px 400px" },
            );
            observer.observe(target);
            cleanup(() => observer.disconnect());
        },
        { flush: "post" },
    );
    return { grid, sentinel, columns, visible };
}
