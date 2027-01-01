export function origin(input: string) {
    const value = input.trim();
    if (!value || value.startsWith("/") || value.includes("\\")) throw Error("URL");
    const u = new URL(/^https?:\/\//i.test(value) ? value : "https://" + value);
    if (!/^https?:$/.test(u.protocol) || u.username || u.password || u.search || u.hash) throw Error("URL");
    return u.origin + u.pathname.replace(/\/+$/, "");
}
