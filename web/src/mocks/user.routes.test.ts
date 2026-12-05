// The MSW routes reach the right store method: fixed paths before /:id, status codes, bodies.

import { setupServer } from "msw/node";
import { afterAll, beforeAll, describe, expect, it } from "vitest";
import { MOCK_DATA } from "./data";
import { handlers } from "./handlers";

const server = setupServer(...handlers);
const API = "http://mock.test";

beforeAll(() => server.listen());
afterAll(() => server.close());

async function call(method: string, path: string, body?: unknown) {
  const res = await fetch(`${API}${path}`, {
    method,
    headers: body === undefined ? {} : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const text = await res.text();
  return { status: res.status, json: text ? JSON.parse(text) : null };
}

describe("mock user routes", () => {
  it("saved screens: create, list with a run, export before /:id, diff, delete with confirm", async () => {
    const screen = { dsl_version: 1, name: "R", filters: { op: "and", children: [{ metric: "roic", cmp: "gte", value: 0.15, missing: "fail" }] } };
    const created = await call("POST", "/api/screens", { name: "ROIC", screen });
    expect(created.status).toBe(201);
    const id = created.json.id as string;
    const list = await call("GET", "/api/screens");
    expect(list.json.screens.at(-1).last_run.build_id).toBe(MOCK_DATA.meta.build_id);
    const exported = await call("GET", "/api/screens/export");
    expect(exported.status).toBe(200);
    expect(exported.json.export.format).toBe("glint.saved-screens");
    expect((await call("GET", `/api/screens/${id}/diff`)).json.diff.previous_build_id).toBeNull();
    expect((await call("POST", `/api/screens/${id}/duplicate`)).status).toBe(201);
    expect((await call("DELETE", `/api/screens/${id}?confirm=nope`)).json.error).toBe("CONFIRMATION_REQUIRED");
    expect((await call("DELETE", `/api/screens/${id}?confirm=ROIC`)).status).toBe(204);
    expect((await call("GET", `/api/screens/${id}`)).status).toBe(404);
  });

  it("watchlists and /api/me", async () => {
    const wl = await call("POST", "/api/watchlists", { name: "W" });
    const ticker = MOCK_DATA.rows[0]!.ticker;
    const added = await call("POST", `/api/watchlists/${wl.json.watchlist.id}/items`, { ticker: ticker.toLowerCase() });
    expect(added.json.watchlist.items[0].ticker).toBe(ticker);
    const noted = await call("PATCH", `/api/watchlists/${wl.json.watchlist.id}/items/${ticker}`, { note: "n" });
    expect(noted.json.watchlist.items[0].note).toBe("n");
    expect((await call("GET", "/api/me")).json.owner.is_local).toBe(true);
    expect((await call("PUT", "/api/me/settings", { theme: "assay" })).json.settings.theme).toBe("assay");
    expect((await call("GET", "/api/me/layout?page=dashboard")).json.layout).toBeNull();
  });
});
