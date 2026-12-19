export interface MediaTitleInfo {
    title: string;
    year: string | null;
}

export function getMediaTitleInfo(fileName: string): MediaTitleInfo {
    const stem = stripExtension(fileName);
    return splitTitleAndYear(stem);
}

function stripExtension(fileName: string): string {
    const lastDot = fileName.lastIndexOf(".");
    return lastDot > 0 ? fileName.substring(0, lastDot) : fileName;
}

function cleanTitle(value: string): string {
    return value
        .replace(/[._]+/g, " ")
        .replace(/[\s-]+$/g, "")
        .replace(/\s{2,}/g, " ")
        .trim();
}

function splitTitleAndYear(stem: string): MediaTitleInfo {
    const bracketedYear = stem.match(/[[(]((?:19|20)\d{2})[\])]/);
    if (bracketedYear?.index !== undefined) {
        const title = cleanTitle(stem.slice(0, bracketedYear.index));
        if (title) {
            return { title, year: bracketedYear[1] };
        }
    }

    const separatedYearPattern = /(?:^|[\s._-])((?:19|20)\d{2})(?=$|[\s._-])/g;
    let separatedYear = separatedYearPattern.exec(stem);
    while (separatedYear) {
        if (separatedYear.index > 0) {
            const title = cleanTitle(stem.slice(0, separatedYear.index));
            if (title) {
                return { title, year: separatedYear[1] };
            }
        }
        separatedYear = separatedYearPattern.exec(stem);
    }

    return { title: cleanTitle(stem), year: null };
}

// These formatters are shared across cards. Keep only the active UI locale.
let scores: Intl.NumberFormat | undefined;
let scoreLocale = "";
let releases: Intl.DateTimeFormat | undefined;
let releaseLocale = "";

export function formatTmdbScore(score: number, locale: string): string {
    if (!scores || scoreLocale !== locale) {
        scores = new Intl.NumberFormat(locale, { style: "percent", maximumFractionDigits: 0 });
        scoreLocale = locale;
    }
    return scores.format(score / 10);
}

/** Provider dates have no time zone; format them without shifting the calendar day. */
export function formatReleaseDate(value: string, locale: string): string {
    const date = new Date(`${value}T12:00:00Z`);
    if (Number.isNaN(date.valueOf())) return value;
    if (!releases || releaseLocale !== locale) {
        releases = new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeZone: "UTC" });
        releaseLocale = locale;
    }
    return releases.format(date);
}

export function formatVoteCount(count: number, locale: string): string {
    return new Intl.NumberFormat(locale, { notation: "compact", maximumFractionDigits: 1 })
        .format(count)
        .replace(/k$/, "K");
}

export function directorNames(credits: Record<string, unknown>[]): string[] {
    const names = new Set<string>();
    for (const credit of credits) {
        if (credit.group === "cast" || credit.department === "Acting") continue;
        if ((credit.job ?? credit.role) !== "Director") continue;
        if (typeof credit.name === "string" && credit.name.trim()) names.add(credit.name.trim());
    }
    return [...names];
}

export function formatDirectors(names: string[], locale: string): string {
    return directorParts(names, locale)
        .map((part) => part.text)
        .join("");
}

export function directorParts(names: string[], locale: string) {
    // British English omits the serial comma. Keep other languages' native conjunctions.
    const list = new Intl.ListFormat(locale.split("-")[0] === "en" ? "en-GB" : locale);
    const groups = new Map<string, string[]>();
    const entries: { name: string; given: string[] }[] = [];
    for (const name of names) {
        // TMDB supplies display names only. Require an exact shared surname after a single given name.
        const match = name.match(/^([\p{Script=Latin}’'-]+) ([\p{Script=Latin}’' -]+)$/u);
        if (!match) {
            entries.push({ name, given: [] });
            continue;
        }
        const [, given, surname] = match;
        const group = groups.get(surname);
        if (group) {
            group.push(given);
        } else {
            const firstNames = [given];
            groups.set(surname, firstNames);
            entries.push({ name: surname, given: firstNames });
        }
    }
    const parts: { text: string; name?: string }[] = [];
    let index = 0;
    for (const part of list.formatToParts(entries.map((entry) => entry.name))) {
        if (part.type === "literal") {
            parts.push({ text: part.value });
            continue;
        }
        const { name, given } = entries[index++];
        if (!given.length) parts.push({ name, text: name });
        for (const first of list.formatToParts(given)) {
            if (first.type === "literal") parts.push({ text: first.value });
            else parts.push({ text: first.value, name: `${first.value} ${name}` });
        }
        if (given.length) parts[parts.length - 1].text += ` ${name}`;
    }
    return parts;
}

export function formatRuntime(seconds: number, t: (key: string, values: Record<string, string | number>) => string) {
    const minutes = Math.floor(seconds / 60);
    if (minutes < 60) return t("mediaDetail.duration.minutes", { minutes });
    return t("mediaDetail.duration.hoursMinutes", {
        hours: Math.floor(minutes / 60),
        minutes: String(minutes % 60).padStart(2, "0"),
    });
}
