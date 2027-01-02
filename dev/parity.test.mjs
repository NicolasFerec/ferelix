import assert from "node:assert/strict";
import test from "node:test";
import parity from "../specs/parity.json" with { type: "json" };
import { checkRoutes, validate } from "./parity.mjs";

test("requires explicit platform coverage for new interfaces", () => {
    assert.throws(() => validate(parity, ["NewView.vue"]), /Unmapped view/);
    const next = structuredClone(parity);
    next.platforms.apple = "Apple TV";
    assert.throws(() => validate(next, []));
});

test("rejects missing evidence and inconsistent client status", () => {
    const next = structuredClone(parity);
    next.features[0].android = [];
    assert.throws(() => validate(next, []), /Missing implementation/);
    next.features[0].android = ["Unknown.kt"];
    assert.throws(() => validate(next, []), /Unknown.kt/);
});

test("keeps the JSON fields read by Android compatible with the shared scenarios", async () => {
    const { default: api } = await import("../clients/web/src/api/openapi.json", { with: { type: "json" } });
    const schemas = api.components.schemas;
    for (const model of ["ItemCardSchema", "ItemDetailSchema", "MediaCardSchema", "MediaFileSchema"]) {
        const fields = schemas[model].properties;
        assert.equal(fields.progress_percent.type, "number", model);
        assert.equal(fields.watched.type, "boolean", model);
        if (model.startsWith("Media")) {
            assert.ok(fields.user_view.anyOf.some(member => member.$ref === "#/components/schemas/MediaViewSchema"));
        } else {
            assert.equal(fields.resume_active.type, "boolean", model);
            assert.ok(fields.remaining_seconds.anyOf.some(member => member.type === "number"));
        }
    }
    const defaults = schemas.PlaybackPreferences.properties;
    assert.equal(defaults.autoplay_next_episode.type, "boolean");
    assert.equal(defaults.prefer_sdh.type, "boolean");
    assert.deepEqual(schemas.SubtitleMode.enum, ["off", "forced", "always"]);
    assert.equal(schemas.PlaybackPreferencesPatch.additionalProperties, false);
    assert.deepEqual(Object.keys(schemas.PlaybackPreferencesPatch.properties).sort(), Object.keys(defaults).sort());
    assert.equal(schemas.FollowedPage.properties.arrivals.type, "integer");
    assert.equal(schemas.FollowedCard.properties.new_arrival.type, "boolean");
    const view = schemas.MediaViewSchema.properties;
    assert.equal(view.resume_active.type, "boolean");
    assert.equal(view.position_seconds.type, "number");
    for (const key of ["default_audio_stream_index", "default_subtitle_stream_index"]) {
        assert.deepEqual(schemas.MediaFileSchema.properties[key].anyOf.map(member => member.type).sort(), ["integer", "null"]);
    }
});

test("flags a new destination even if an existing component renders it", () => {
    const routes = [{routes: {web: ["home"], android: ["home"]}}];
    const web = 'path: "/", name: "home"';
    const native = 'composable("home")';
    checkRoutes(routes, web, native);
    assert.throws(() => checkRoutes(routes, web, native + ' composable("new")'), /android routes/);
    assert.throws(() => checkRoutes(routes, web + ' path: "/new", name: "new"', native), /web routes/);
});

test("requires visual references for every active player menu", () => {
    for (const screen of ["controls-audio", "controls-subtitles", "controls-quality"]) {
        const next = structuredClone(parity);
        const tracks = next.features.find(row => row.id === "tracks");
        tracks.menus = tracks.menus.filter(name => name !== screen);
        assert.throws(() => validate(next, []), new RegExp("Missing capture for " + screen));
    }
});
