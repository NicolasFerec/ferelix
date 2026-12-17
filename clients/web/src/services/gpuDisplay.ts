import type { HardwareAccelerationStatus } from "@/api/client";

type Devices = NonNullable<HardwareAccelerationStatus["devices"]>;

function modelName(device: Devices[number]): string {
    const model = device.name
        .replace(/^(?:NVENC\/NVDEC|VAAPI|QSV)\s*-\s*/i, "")
        .replace(/^(?:Intel Quick Sync|VAAPI)\b.*/i, "")
        .replace(/\s*\/dev\/dri\/.*/, "")
        .trim();
    if (!model || /^(?:renderD\d+|qsv|vaapi|nvenc|gpu|device [\da-f]+)$/i.test(model)) return "";
    if (/^(?:GeForce|Quadro|RTX)\b/i.test(model)) return `NVIDIA ${model}`;
    if (/^Radeon\b/i.test(model)) return `AMD ${model}`;
    if (/^(?:UHD|Iris|Arc|HD Graphics)\b/i.test(model)) return `Intel ${model}`;
    return model;
}

export function gpuName(devices: Devices, fallback: string): string {
    const models = devices.map(modelName).filter(Boolean);
    return (
        models.find((name) => /GeForce|Radeon|Graphics|Quadro|RTX|Iris|Arc\b/i.test(name)) ||
        models[0] ||
        (devices.some((d) => d.type === "qsv") ? "Intel" : fallback)
    );
}

const labels: Record<string, string> = { h264: "H.264", h265: "HEVC", hevc: "HEVC", vp9: "VP9", av1: "AV1" };
export function codecLabel(codec: string) {
    return labels[codec.toLowerCase()] ?? codec.toUpperCase();
}

function codecKey(name: string) {
    return name.toLowerCase() === "h265" ? "hevc" : name.toLowerCase();
}

export function gpuCapabilities(devices: Devices) {
    const decode = new Set<string>();
    const encode = new Set<string>();
    const hdr = new Set<string>();
    for (const device of devices) {
        for (const cap of device.capabilities ?? []) {
            if (cap.can_decode) decode.add(codecKey(cap.codec));
            if (cap.can_encode) encode.add(codecKey(cap.codec));
        }
        for (const path of device.hdr_paths ?? []) {
            if (path.endsWith("-cpu")) continue;
            const codec = path.split(" ")[0];
            if (codec) hdr.add(codecKey(codec));
        }
    }
    return { decode: [...decode], encode: [...encode], hdr: [...hdr] };
}
