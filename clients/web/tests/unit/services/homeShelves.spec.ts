import { expect, it } from "vitest";
import type { ItemCard } from "@/api/client";
import { personalShelves } from "@/services/homeShelves";

it("keeps resume and available followed titles when another shelf fails", async () => {
    const movie = { id: 1, kind: "movie", availability: "available" } as ItemCard;
    const followed = {
        item: movie,
        title: "Movie",
        new_arrival: true,
        kind: "movie" as const,
        item_id: 1,
        tmdb_id: 501,
        year: 2024,
        poster: null,
    };
    const result = await personalShelves({
        active: Promise.resolve([movie]),
        next: Promise.reject(new Error("offline")),
        saved: Promise.reject(new Error("offline")),
        followed: Promise.resolve({ titles: [followed, { ...followed, item: null }], arrivals: 1, has_more: false }),
    });
    expect(result).toEqual({ complete: false, resume: [movie], saved: undefined, followed: [followed], arrivals: 1 });
});
