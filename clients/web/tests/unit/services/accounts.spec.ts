import { beforeEach, describe, expect, it, vi } from "vitest";
import {
    account,
    accounts,
    autoKey,
    forget,
    type Grant,
    moveAccount,
    selectAccount,
    startAccount,
    storeGrant,
} from "@/services/accounts";

const grant = (id: number) =>
    ({ session_id: String(id), user: { id }, access_token: "access" + id, refresh_token: "refresh" + id }) as Grant;
describe("local Ferelix accounts", () => {
    beforeEach(() => {
        // The global test setup uses one no-op mock for both storage areas.
        const frame = document.createElement("iframe");
        document.body.append(frame);
        vi.stubGlobal("localStorage", frame.contentWindow?.localStorage);
        vi.stubGlobal("sessionStorage", frame.contentWindow?.sessionStorage);
        frame.remove();
        localStorage.clear();
        sessionStorage.clear();
    });
    it("caps saved accounts at five and maintains installation order across tabs and renewals", () => {
        const order = [9, 4, 8, 1, 3];
        for (const id of order) storeGrant(grant(id));
        expect(() => storeGrant(grant(7))).toThrow("Account limit reached");
        selectAccount("4");
        storeGrant(grant(8), false);
        sessionStorage.clear();
        startAccount();
        expect(accounts().map((entry) => entry.user.id)).toEqual(order);
        forget("4");
        storeGrant(grant(4));
        expect(accounts().map((entry) => entry.user.id)).toEqual([9, 8, 1, 3, 4]);
    });
    it("keeps a custom order after rotation and appends a reconnected profile", () => {
        for (const id of [1, 2, 3]) storeGrant(grant(id));
        moveAccount("3", 0);
        storeGrant(grant(2), false);
        sessionStorage.clear();
        startAccount();
        expect(accounts().map((entry) => entry.user.id)).toEqual([3, 1, 2]);
        forget("3");
        storeGrant({ ...grant(3), session_id: "new-session" });
        expect(accounts().map((entry) => entry.user.id)).toEqual([1, 2, 3]);
    });
    it("opens a sole account and prompts when a second is added", () => {
        storeGrant(grant(1));
        sessionStorage.clear();
        startAccount();
        expect(account()?.user.id).toBe(1);
        storeGrant(grant(2));
        sessionStorage.clear();
        startAccount();
        expect(account()).toBeNull();
        expect(accounts()).toHaveLength(2);
    });
    it("keeps a tab selection while other tabs select or refresh", () => {
        storeGrant(grant(1));
        storeGrant(grant(2));
        selectAccount("1");
        storeGrant({ ...grant(2), access_token: "renewed" }, false);
        startAccount();
        expect(account()?.user.id).toBe(1);
        expect(account("2")?.access_token).toBe("renewed");
        forget("2");
        expect(account()?.user.id).toBe(1);
    });
    it("restores the last account only on opt-in, without adding duplicates", () => {
        storeGrant(grant(1));
        storeGrant(grant(2));
        storeGrant(grant(2));
        localStorage.setItem(autoKey, "1");
        sessionStorage.clear();
        startAccount();
        expect(account()?.user.id).toBe(2);
        expect(accounts()).toHaveLength(2);
        forget("2");
        startAccount();
        expect(account()?.user.id).toBe(1);
    });
});
