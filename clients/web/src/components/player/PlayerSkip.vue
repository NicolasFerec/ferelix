<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from "vue";
import type { PlaybackInfoResponse } from "@/api/client";

const props = defineProps<{
    info?: Pick<PlaybackInfoResponse, "MediaSegments" | "SkipPreferences">;
    position: number;
    duration?: number;
    playing: boolean;
    hidden: boolean;
}>();
const emit = defineEmits<{ seek: [seconds: number] }>();
const consumed = new Set<number>();
const undo = ref<number>();
let timer: ReturnType<typeof setTimeout>;
onUnmounted(() => clearTimeout(timer));
const current = computed(() => props.info?.MediaSegments?.find(segment =>
    segment.start_ms <= props.position * 1000 && props.position * 1000 < segment.end_ms &&
    props.info?.SkipPreferences?.[segment.kind] !== "off",
));

function skip(automatic = false) {
    const segment = current.value;
    if (!segment) return;
    const end = segment.end_ms / 1000;
    const target = automatic && props.duration ? Math.min(end, props.duration - 5.5) : end;
    if (target <= props.position) return;
    consumed.add(segment.start_ms);
    undo.value = props.position;
    emit("seek", target);
}
watch([undo, () => props.hidden], ([target, hidden]) => {
    clearTimeout(timer);
    if (target != null && !hidden) timer = setTimeout(() => { undo.value = undefined; }, 5000);
});
function activate() {
    if (undo.value == null) return skip();
    clearTimeout(timer);
    const target = undo.value;
    undo.value = undefined;
    emit("seek", target);
}
watch(() => props.position, (now, before) => {
    if (now < before - 0.5 && current.value) consumed.add(current.value.start_ms);
});
watch([current, () => props.playing, () => props.hidden, undo], ([segment, playing, hidden]) => {
    if (segment?.automatic && playing && !hidden && undo.value == null &&
        props.info?.SkipPreferences?.[segment.kind] === "auto" && !consumed.has(segment.start_ms)) skip(true);
}, { immediate: true, flush: "post" });
const visible = computed(() => !props.hidden && (undo.value != null || !!current.value));
defineExpose({ visible, activate });
</script>

<template>
    <button v-if="visible" type="button"
        class="button-primary absolute right-6 bottom-[min(9rem,35%)] z-40 pointer-events-auto"
        @click.stop="activate" @keydown.stop="$event.key === 'Enter' && $event.repeat && $event.preventDefault()" @dblclick.stop>
        {{ $t(undo != null ? "segments.undo" : current?.kind === "intro" ? "segments.skipIntro" : "segments.skipCredits") }}
    </button>
</template>
