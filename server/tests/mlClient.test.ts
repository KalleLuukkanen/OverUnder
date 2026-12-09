// the ml-api client: the who's-out lists it accepts, and how it answers when the model service fails
import { afterEach, describe, expect, it, vi } from "vitest";
import { getModelChance, parseOut } from "../mlClient.js";

describe("parseOut", () => {
    it("tells 'not given' (the model guesses) from 'nobody out' and a list of ids", () => {
        expect(parseOut(undefined)).toBeUndefined();
        expect(parseOut([])).toEqual([]);
        expect(parseOut([1630162, 1629029])).toEqual([1630162, 1629029]);
    });

    it("refuses anything but a short list of positive whole ids", () => {
        expect(parseOut("1630162")).toBeNull();
        expect(parseOut([1.5])).toBeNull();
        expect(parseOut([-1])).toBeNull();
        expect(parseOut(["1630162"])).toBeNull();
        expect(parseOut(Array.from({ length: 21 }, (_, i) => i + 1))).toBeNull();   // a rotation is ~10
    });
});

describe("getModelChance", () => {
    afterEach(() => vi.unstubAllGlobals());

    // the model service answering with a status and a JSON body
    const answer = (status: number, body: unknown) =>
        vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(body), { status })));

    it("passes the who's-out on as query parameters", async () => {
        answer(200, { model: "lgbm-v3", over: 0.4 });
        await getModelChance(1641705, "pts", 28.5, { out: [1, 2], back: [] });
        const url = new URL((fetch as unknown as ReturnType<typeof vi.fn>).mock.calls[0][0] as string);
        expect(url.pathname).toBe("/players/1641705/chance");
        expect(Object.fromEntries(url.searchParams)).toEqual({ stat: "pts", line: "28.5", out: "1,2", back: "" });
    });

    it("returns the model's answer", async () => {
        answer(200, { model: "lgbm-v3", over: 0.4 });
        expect(await getModelChance(1, "pts", 20.5)).toEqual({ ok: true, data: { model: "lgbm-v3", over: 0.4 } });
    });

    it("passes on the service's own reason for a 404 or 503", async () => {
        answer(404, { detail: "No upcoming game for this player" });
        expect(await getModelChance(1, "pts", 20.5)).toEqual({ ok: false, status: 404, error: "No upcoming game for this player" });
        answer(503, { detail: "The model is still starting" });
        expect(await getModelChance(1, "pts", 20.5)).toEqual({ ok: false, status: 503, error: "The model is still starting" });
    });

    it("never throws when the service is down or broken", async () => {
        vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("fetch failed"); }));
        expect(await getModelChance(1, "pts", 20.5)).toEqual({ ok: false, status: 503, error: "The model is not available right now" });
        answer(500, "Internal Server Error");
        expect(await getModelChance(1, "pts", 20.5)).toMatchObject({ ok: false, status: 502 });
    });
});
