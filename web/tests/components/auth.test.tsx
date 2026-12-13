import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { AuthProvider, RequireAuth } from "@/components/auth-provider";
import { LoginForm } from "@/components/login-form";
import { setCsrfToken } from "@/lib/api/client";

const router = vi.hoisted(() => ({ replace: vi.fn(), push: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => router, usePathname: () => "/grab" }));

const json = (body: unknown, init: ResponseInit = {}) =>
  new Response(JSON.stringify(body), { headers: { "Content-Type": "application/json" }, ...init });

let fetchMock: ReturnType<typeof vi.fn>;
beforeEach(() => {
  router.replace.mockReset();
  fetchMock = vi.fn();
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => {
  vi.unstubAllGlobals();
  setCsrfToken(null);
});

describe("auth guard", () => {
  it("redirects an anonymous visitor to /login", async () => {
    fetchMock.mockResolvedValue(json({ authenticated: false, username: null, csrf_token: null }));
    render(<AuthProvider><RequireAuth><p>secret page</p></RequireAuth></AuthProvider>);
    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/login"));
    expect(screen.queryByText("secret page")).toBeNull();
  });

  it("renders the page for an authenticated session", async () => {
    fetchMock.mockResolvedValue(json({ authenticated: true, username: "admin", csrf_token: "t" }));
    render(<AuthProvider><RequireAuth><p>secret page</p></RequireAuth></AuthProvider>);
    expect(await screen.findByText("secret page")).toBeInTheDocument();
    expect(router.replace).not.toHaveBeenCalled();
  });
});

describe("login form", () => {
  function renderLogin() {
    fetchMock.mockResolvedValueOnce(json({ authenticated: false, username: null, csrf_token: null }));
    render(<AuthProvider><LoginForm /></AuthProvider>);
  }

  it("shows the rate-limit message with the Retry-After delay", async () => {
    renderLogin();
    fetchMock.mockResolvedValueOnce(
      json({ error: { code: "too_many_attempts", message: "x" } }, { status: 429, headers: { "Retry-After": "600" } }),
    );
    const user = userEvent.setup();
    await user.type(screen.getByLabelText(/Username/), "admin");
    await user.type(screen.getByLabelText(/Password/), "pw");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText(/Try again in 10 minutes/)).toBeInTheDocument();
  });

  it("shows one generic message for a bad login and clears the password", async () => {
    renderLogin();
    fetchMock.mockResolvedValueOnce(json({ error: { code: "invalid_credentials", message: "x" } }, { status: 401 }));
    const user = userEvent.setup();
    await user.type(screen.getByLabelText(/Username/), "admin");
    await user.type(screen.getByLabelText(/Password/), "pw");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("Incorrect username or password.")).toBeInTheDocument();
    expect(screen.getByLabelText(/Password/)).toHaveValue("");
  });

  it("goes to /grab after a successful login", async () => {
    renderLogin();
    fetchMock.mockResolvedValueOnce(json({ authenticated: true, username: "admin", csrf_token: "t" }));
    const user = userEvent.setup();
    await user.type(screen.getByLabelText(/Username/), "admin");
    await user.type(screen.getByLabelText(/Password/), "pw");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/grab"));
  });

  it("has no registration option", () => {
    renderLogin();
    expect(screen.queryByText(/sign up|register|create an account/i)).toBeNull();
  });
});
