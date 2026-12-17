import { computed, onUnmounted, type Ref, ref } from "vue";

export const MIN_GAMMA = 0.7;
export const MAX_GAMMA = 1.3;
export type GammaProfile = "sdr" | "hdrOnSdr" | "hdrOnHdr";

function storageKey(profile: GammaProfile) {
    return `ferelix.player.gamma.${profile}`;
}

function validGamma(value: number) {
    return Number.isFinite(value) && value >= MIN_GAMMA && value <= MAX_GAMMA;
}

function readGamma(profile: GammaProfile) {
    try {
        const value = Number(localStorage.getItem(storageKey(profile)));
        return validGamma(value) ? value : 1;
    } catch {
        return 1;
    }
}

export function usePlayerGamma(isHdrVideo: Ref<boolean>) {
    const display = window.matchMedia("(dynamic-range: high)");
    const hdrDisplay = ref(display.matches);
    const onDisplayChange = (event: MediaQueryListEvent) => {
        hdrDisplay.value = event.matches;
    };
    display.addEventListener("change", onDisplayChange);
    onUnmounted(() => display.removeEventListener("change", onDisplayChange));

    const gammaProfile = computed<GammaProfile>(() => {
        if (!isHdrVideo.value) return "sdr";
        return hdrDisplay.value ? "hdrOnHdr" : "hdrOnSdr";
    });
    const preferences = ref({
        sdr: readGamma("sdr"),
        hdrOnSdr: readGamma("hdrOnSdr"),
        hdrOnHdr: readGamma("hdrOnHdr"),
    });
    const gamma = computed(() => preferences.value[gammaProfile.value]);

    function setGamma(value: number) {
        if (!validGamma(value)) return;
        const profile = gammaProfile.value;
        preferences.value[profile] = value;
        try {
            if (value === 1) localStorage.removeItem(storageKey(profile));
            else localStorage.setItem(storageKey(profile), String(value));
        } catch {
            // Keep the live adjustment available when storage is disabled.
        }
    }

    return { gamma, gammaProfile, setGamma };
}
