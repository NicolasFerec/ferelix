export function keyName(e: KeyboardEvent) {
    const codes: Record<number, string> = {
        10009: "Escape",
        461: "Escape",
        10252: "MediaPlayPause",
        415: "MediaPlay",
        19: "MediaPause",
        413: "MediaStop",
        417: "MediaFastForward",
        412: "MediaRewind",
        13: "Enter",
        37: "ArrowLeft",
        38: "ArrowUp",
        39: "ArrowRight",
        40: "ArrowDown",
        65376: "Done",
        65385: "Cancel",
    };
    return codes[e.keyCode] || e.key;
}
