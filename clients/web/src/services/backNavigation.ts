import type { RouteLocationNormalizedLoaded, Router } from "vue-router";
import { safeReturnTo } from "./authNavigation";

export function backDestination(route: RouteLocationNormalizedLoaded, previous: unknown, fallback = "/") {
    const target = safeReturnTo(route.query.returnTo ?? previous ?? fallback);
    const path = target.split(/[?#]/, 1)[0].replace(/\/$/, "");
    if (path === route.path?.replace(/\/$/, "") || path.startsWith("/play/")) return safeReturnTo(fallback);
    return target;
}

export function navigateBack(router: Router, destination: string) {
    // A push here would make the page we're leaving the next Back destination.
    if (router.options.history.state.back === destination) router.back();
    else void router.replace(destination);
}
