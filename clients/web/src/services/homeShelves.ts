import type { components } from "../api/types";
import { continueWatching } from "./cardState";

type Schema = components["schemas"];

// A failed request must not erase a cached shelf or hide other successful shelves.
export async function personalShelves(requests: {
    active: Promise<Schema["ItemCardSchema"][]>;
    next: Promise<Schema["ItemCardSchema"][]>;
    saved: Promise<Schema["MediaCardSchema"][]>;
    followed: Promise<Schema["FollowedPage"]>;
}) {
    const [active, next, saved, followed] = await Promise.allSettled([
        requests.active,
        requests.next,
        requests.saved,
        requests.followed,
    ]);
    return {
        complete: [active, next, saved, followed].every((result) => result.status === "fulfilled"),
        resume:
            active.status === "fulfilled"
                ? continueWatching(active.value, next.status === "fulfilled" ? next.value : [])
                : undefined,
        saved: saved.status === "fulfilled" ? saved.value : undefined,
        followed:
            followed.status === "fulfilled"
                ? followed.value.titles.filter((f) => f.item?.availability === "available")
                : undefined,
        arrivals: followed.status === "fulfilled" ? followed.value.arrivals : undefined,
    };
}
