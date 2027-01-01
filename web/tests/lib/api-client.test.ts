import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError, api, getCsrfToken, setCsrfToken, setUnauthorizedHandler } from "@/lib/api/client";
import { getSession, login, logout, changePassword } from "@/lib/api/endpoints";
import { describeApiError, describeValidationDetails } from "@/lib/api/errors";

function json(body: unknown, init: ResponseInit = {}): Response {
  return new Response(JSON.stringify(body), {
    headers: { "Content-Type": "application/json", ...(init.headers ?? {}) },
    ...init,
  });
}

let fetchMock: ReturnType<typeof vi.fn>;
const headersOf = (call: number) => (fetchMock.mock.calls[call]![1] as RequestInit).headers as Record<string, string>;

beforeEach(() => {
  fetchMock = vi.fn();
  vi.stubGlobal("fetch", fetchMock);
  setCsrfToken("tok-1");
  setUnauthorizedHandler(null);
});
afterEach(() => {
  vi.unstubAllGlobals();
  setCsrfToken(null);
  setUnauthorizedHandler(null);
});

describe("CSRF header (R11.2)", () => {
  it.each(["post", "put"] as const)("is sent on %s", async (method) => {
    fetchMock.mockResolvedValue(json({}));
    await api[method]("/api/x", { json: {} });
    expect(headersOf(0)["X-CSRF-Token"]).toBe("tok-1");
  });

  it("is not sent on GET", async () => {
    fetchMock.mockResolvedValue(json({}));
    await api.get("/api/x");
    expect(headersOf(0)["X-CSRF-Token"]).toBeUndefined();
  });

  it("is refreshed once and the request retried after a 403", async () => {
    fetchMock
      .mockResolvedValueOnce(json({ error: { code: "csrf_invalid", message: "x" } }, { status: 403 }))
      .mockResolvedValueOnce(json({ authenticated: true, username: "admin", csrf_token: "tok-2" }))
      .mockResolvedValueOnce(json({ ok: 1 }));
    await expect(api.post("/api/x", { json: {} })).resolves.toEqual({ ok: 1 });
    expect(headersOf(2)["X-CSRF-Token"]).toBe("tok-2");
  });

  it("is taken from the session and login responses and kept in memory only", async () => {
    setCsrfToken(null);
    fetchMock.mockResolvedValueOnce(json({ authenticated: true, username: "admin", csrf_token: "from-session" }));
    await getSession();
    expect(getCsrfToken()).toBe("from-session");
    fetchMock.mockResolvedValueOnce(json({ authenticated: true, username: "admin", csrf_token: "from-login" }));
    await login("admin", "pw");
    expect(getCsrfToken()).toBe("from-login");
    expect(localStorage.length + sessionStorage.length).toBe(0);
  });

  it("is replaced by the rotated token after a password change", async () => {
    fetchMock.mockResolvedValueOnce(json({ authenticated: true, username: "admin", csrf_token: "rotated" }));
    await changePassword({ current_password: "a", new_password: "b", confirm_password: "b" });
    expect(getCsrfToken()).toBe("rotated");
  });

  it("is dropped on logout", async () => {
    fetchMock.mockResolvedValueOnce(new Response(null, { status: 204 }));
    await logout();
    expect(getCsrfToken()).toBeNull();
  });
});

describe("401 handling (R11.1)", () => {
  it("calls the unauthorized handler and clears the token", async () => {
    const handler = vi.fn();
    setUnauthorizedHandler(handler);
    fetchMock.mockResolvedValue(json({ error: { code: "not_authenticated", message: "x" } }, { status: 401 }));
    await expect(api.get("/api/settings")).rejects.toBeInstanceOf(ApiError);
    expect(handler).toHaveBeenCalledOnce();
    expect(getCsrfToken()).toBeNull();
  });

  it("does not redirect on a wrong password at login", async () => {
    const handler = vi.fn();
    setUnauthorizedHandler(handler);
    fetchMock.mockResolvedValue(json({ error: { code: "invalid_credentials", message: "x" } }, { status: 401 }));
    await expect(login("a", "b")).rejects.toMatchObject({ code: "invalid_credentials" });
    expect(handler).not.toHaveBeenCalled();
  });
});

describe("error envelope (R11.4)", () => {
  it("parses code, message and 422 details", async () => {
    const details = [{ loc: ["body", "subject"], type: "missing", msg: "Field required" }];
    fetchMock.mockResolvedValue(json({ error: { code: "validation_error", message: "m", details } }, { status: 422 }));
    const error = await api.post("/api/x", { json: {} }).catch((e: unknown) => e);
    expect(error).toMatchObject({ status: 422, code: "validation_error", details });
  });

  it("reads Retry-After on a 429", async () => {
    fetchMock.mockResolvedValue(
      json({ error: { code: "too_many_attempts", message: "m" } }, { status: 429, headers: { "Retry-After": "125" } }),
    );
    const error = (await api.post("/api/x").catch((e: unknown) => e)) as ApiError;
    expect(error.retryAfterSeconds).toBe(125);
    expect(describeApiError(error)).toContain("3 minutes");
  });

  it("maps a non-JSON error to an http_<status> code", async () => {
    fetchMock.mockResolvedValue(new Response("<html>bad gateway</html>", { status: 502 }));
    await expect(api.get("/api/x")).rejects.toMatchObject({ code: "http_502" });
  });

  it("maps a network failure to network_error", async () => {
    fetchMock.mockRejectedValue(new TypeError("Failed to fetch"));
    await expect(api.get("/api/x")).rejects.toMatchObject({ code: "network_error", status: 0 });
  });

  it("returns undefined for a 204", async () => {
    fetchMock.mockResolvedValue(new Response(null, { status: 204 }));
    await expect(api.post("/api/x")).resolves.toBeUndefined();
  });

  it("describes validation details in English without raw values", () => {
    const error = new ApiError(422, "validation_error", "m", {
      details: [
        { loc: ["body", "post_date"], type: "value_error", msg: "Value error, post date must be a valid DD.MM.YYYY date" },
        { loc: ["body", "groups", 0], type: "string_too_long", msg: "x" },
      ],
    });
    const lines = describeValidationDetails(error);
    expect(lines[0]).toContain("Post date");
    expect(lines[1]).toContain("Group(s)");
    expect(lines[1]).toContain("too long");
  });

  it("uses relative /api paths with same-origin credentials", async () => {
    fetchMock.mockResolvedValue(json({}));
    await api.get("/api/settings");
    expect(fetchMock.mock.calls[0]![0]).toBe("/api/settings");
    expect((fetchMock.mock.calls[0]![1] as RequestInit).credentials).toBe("same-origin");
  });
});
