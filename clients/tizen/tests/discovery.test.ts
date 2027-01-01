import { describe, expect, it } from "vitest";
import fixture from "../../../contracts/fixtures/ferelix-mdns.json";
import { broadcastQuestion, question, readAnnouncement, readBroadcast } from "../../web/src/services/lanDiscovery";

// Unicast DNS-SD answer generated with python-zeroconf's
// construct_outgoing_unicast_answers and the Ferelix service definition.
const bytes = Uint8Array.from(fixture.reply.match(/../g)!, (x) => Number.parseInt(x, 16));
const source = Uint8Array.from(fixture.source.split("."), Number);
describe("Local Ferelix discovery", () => {
    it("asks for the announced service and decodes the compressed PTR, A and SRV records", () => {
        const query = question(0x4645);
        expect(query.slice(12)).toEqual(bytes.slice(12, 37));
        expect(readAnnouncement(bytes, 0x4645, source)).toEqual([
            { name: "Ferelix (salon)", url: "http://192.168.1.40:8659" },
        ]);
    });
    it("ignores incomplete, stale, unrelated or redirected announcements", () => {
        const read = (data: Uint8Array) => readAnnouncement(data, 0x4645, source);
        for (let i = 0; i < bytes.length; i++) expect(read(bytes.slice(0, i))).toEqual([]);
        expect(readAnnouncement(bytes, 12, source)).toEqual([]);
        expect(readAnnouncement(bytes, 0x4645, new Uint8Array([192, 168, 1, 7]))).toEqual([]);
        for (const [index, patch] of [
            [13, [65]], // unrelated question
            [37, [192, 37]], // compression loop
            [43, [0, 0, 0, 0]], // goodbye
            [105, [0, 0]], // zero port
        ] as const) {
            const invalid = bytes.slice();
            invalid.set(patch, index);
            expect(read(invalid)).toEqual([]);
        }
    });
});

describe("FERELIX/1 discovery", () => {
    const { nonce, packet } = broadcastQuestion();
    const encoder = new TextEncoder();
    const reply = (fields: object) => encoder.encode(JSON.stringify({ ferelix: 1, nonce, ...fields }));
    it("uses a fresh 128-bit challenge and the responding host for local HTTP", () => {
        expect(new TextDecoder().decode(packet)).toMatch(/^FERELIX[/]1 [0-9a-f]{32}$/);
        expect(broadcastQuestion().nonce).not.toBe(nonce);
        expect(readBroadcast(reply({ port: 8659 }), nonce, source)).toEqual([
            { name: "Ferelix", url: "http://192.168.1.40:8659" },
        ]);
        const url = "https://media.example.org:8443/ferelix";
        expect(readBroadcast(reply({ url }), nonce, source)).toEqual([{ name: "Ferelix", url }]);
    });
    it("rejects stale, ambiguous, malformed and nonlocal replies", () => {
        const url = "https://example.org";
        for (const fields of [
            { url, port: 8659 }, { url, nonce: "old" }, { url, ferelix: 2 },
            { port: 0 }, { port: 65536 }, { port: "80" }, { port: 20.5 },
            { url: "http://example.org" }, { url: "https://user@example.org" },
            { url: url + "?secret=1" }, { url: url + "/../test" }, { url: url + "#x" },
            { url: url + ":0" }, { url: url + "/" + "a".repeat(512) },
        ]) expect(readBroadcast(reply(fields), nonce, source)).toEqual([]);
        expect(readBroadcast(reply({ url }), nonce, new Uint8Array([8, 8, 8, 8]))).toEqual([]);
        expect(readBroadcast(encoder.encode("{"), nonce, source)).toEqual([]);
    });
});
