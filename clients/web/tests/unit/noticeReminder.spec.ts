import { describe, expect, it } from "vitest";
import type { Notice } from "@/api/client";
import { reminder } from "@/services/noticeReminder";

const n: Notice = {
    id: 8,
    revision: 2,
    kind: "maintenance",
    title: "Maintenance",
    message: "Soon",
    reminder: true,
    receipt: true,
    seen: true,
    starts: 0,
    expires: null,
    maintenance: 3600000,
};
describe("maintenance reminders", () => {
    it("selects only the closest reminder and respects the announcement lifetime", () => {
        expect(reminder(n, 1)).toBeUndefined();
        expect(reminder(n, 1800000)).toBe("ferelix-notice-8-2-30");
        expect(reminder(n, 3000000)).toBe("ferelix-notice-8-2-10");
        expect(reminder(n, 3480000)).toBe("ferelix-notice-8-2-2");
        expect(reminder(n, 3600000)).toBeUndefined();
        expect(reminder({ ...n, expires: 5 }, 3000000)).toBeUndefined();
        expect(reminder({ ...n, reminder: false }, 3000000)).toBeUndefined();
    });
    it("shows urgent announcements only once per revision", () => {
        const a = { ...n, maintenance: null, kind: "urgent" as const };
        expect(reminder(a, 2000)).toBe(reminder(a, 1000));
        expect(reminder({ ...a, revision: 3 }, 2000)).not.toBe(reminder(a, 1000));
    });
});
