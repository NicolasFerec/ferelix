import { describe, expect, it } from "vitest";
import fixture from "../../../contracts/fixtures/ferelix-mdns.json";
import { question, readAnnouncement } from "../../web/src/services/lanDiscovery";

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
