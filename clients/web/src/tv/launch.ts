export function launchReady(login: boolean, loaded: boolean, failed: boolean) {
    return login || loaded || failed;
}

export function showLaunch(wordmark: string) {
    let cover = document.getElementById("launch");
    if (!cover) {
        cover = document.createElement("div");
        cover.id = "launch";
        const image = new Image();
        image.alt = "Ferelix";
        image.src = wordmark;
        cover.append(image);
        document.body.append(cover);
    }
    const block = (event: KeyboardEvent) => {
        if (["Escape", "Backspace", "Back"].includes(event.key) || event.keyCode === 10009) return;
        event.preventDefault();
        event.stopImmediatePropagation();
    };
    window.addEventListener("keydown", block, true);
    const remove = () => {
        window.removeEventListener("keydown", block, true);
        cover.remove();
    };
    // Never hide a retry action indefinitely when a server fails to respond.
    const timeout = window.setTimeout(remove, 8050);
    return async () => {
        const image = cover.querySelector("img");
        if (image?.getAnimations) await Promise.allSettled(image.getAnimations().map((a) => a.finished));
        if (!cover.isConnected) return;
        cover.classList.add("leaving");
        if (cover.getAnimations) await Promise.allSettled(cover.getAnimations().map((a) => a.finished));
        window.clearTimeout(timeout);
        remove();
    };
}
