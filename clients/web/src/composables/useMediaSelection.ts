import { computed, onScopeDispose, type Ref, ref, shallowRef, watch } from "vue";

// Only one list owns the floating action bar on pages with several rows.
const owner = shallowRef<symbol>();
const pending = ref(false);

type Modifiers = Pick<MouseEvent, "ctrlKey" | "metaKey" | "shiftKey">;

export function useMediaSelection(ids: Ref<number[]>) {
    const key = Symbol();
    const selected = ref(new Set<number>());
    const active = computed(() => owner.value === key && selected.value.size > 0);
    const anchor = ref<number>();
    const hovered = ref<number>();
    const shift = ref(false);
    const additive = ref(false);

    function clear() {
        selected.value.clear();
        anchor.value = undefined;
        hovered.value = undefined;
        resetKeys();
        if (owner.value === key) {
            owner.value = undefined;
            pending.value = false;
        }
    }

    // Preview and commit use the same anchor, visible order and set operations.
    function proposal(id: number, range: boolean, add: boolean) {
        const start = anchor.value === undefined ? -1 : ids.value.indexOf(anchor.value);
        const end = ids.value.indexOf(id);
        const next = new Set(selected.value);
        if (range && start >= 0 && end >= 0) {
            if (!add) next.clear();
            for (const value of ids.value.slice(Math.min(start, end), Math.max(start, end) + 1)) next.add(value);
        } else if (next.has(id)) next.delete(id);
        else next.add(id);
        return next;
    }

    const displayed = computed(() =>
        active.value && !pending.value && hovered.value !== undefined && (shift.value || additive.value)
            ? proposal(hovered.value, shift.value, additive.value)
            : selected.value,
    );

    function choose(id: number, event: MouseEvent) {
        if (pending.value) return;
        owner.value = key;
        selected.value = proposal(id, event.shiftKey, event.ctrlKey || event.metaKey);
        if (!event.shiftKey || anchor.value === undefined) anchor.value = id;
        if (!selected.value.size) clear();
        // Keep the committed result visible until the pointer moves again.
        hovered.value = undefined;
    }

    function selectAll() {
        if (!active.value || pending.value) return;
        hovered.value = undefined;
        selected.value = new Set(ids.value);
    }

    function modifiers(event: Modifiers) {
        shift.value = event.shiftKey;
        additive.value = event.ctrlKey || event.metaKey;
    }

    function resetKeys() {
        shift.value = false;
        additive.value = false;
    }

    function hover(id: number | undefined, event: MouseEvent) {
        if (!active.value) return;
        hovered.value = id;
        modifiers(event);
    }

    function onKey(event: KeyboardEvent) {
        if (!active.value || pending.value || event.defaultPrevented) return;
        if (event.target instanceof Element && event.target.closest("input,textarea,select,[contenteditable],dialog"))
            return;
        modifiers(event);
        if (event.key === "Escape") clear();
        else if (additive.value && event.key.toLowerCase() === "a") selectAll();
        else return;
        event.preventDefault();
    }

    watch(
        owner,
        (next) => {
            if (next !== key) clear();
        },
        { flush: "sync" },
    );
    watch(ids, (values) => {
        if (!active.value) return;
        const visible = new Set(values);
        for (const id of selected.value) if (!visible.has(id)) selected.value.delete(id);
        if (anchor.value && !visible.has(anchor.value)) anchor.value = undefined;
        if (hovered.value && !visible.has(hovered.value)) hovered.value = undefined;
        if (!selected.value.size) clear();
    });
    watch(active, (value, _, onCleanup) => {
        if (!value) return;
        document.addEventListener("keydown", onKey);
        document.addEventListener("keyup", modifiers);
        window.addEventListener("blur", resetKeys);
        onCleanup(() => {
            document.removeEventListener("keydown", onKey);
            document.removeEventListener("keyup", modifiers);
            window.removeEventListener("blur", resetKeys);
        });
    });
    onScopeDispose(clear);
    return { selected, displayed, active, busy: pending, choose, selectAll, clear, hover };
}
