import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { AuthProvider } from "@/components/auth-provider";
import { LoginForm } from "@/components/login-form";
import { I18nProvider } from "@/lib/i18n/provider";
import { LOCALE_STORAGE_KEY } from "@/lib/i18n/translate";

const router = vi.hoisted(() => ({ replace: vi.fn(), push: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => router, usePathname: () => "/login" }));

beforeEach(() => {
  window.localStorage.clear();
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(JSON.stringify({ authenticated: false }), { headers: { "Content-Type": "application/json" } })),
  );
});
afterEach(() => vi.unstubAllGlobals());

async function renderLogin() {
  render(
    <I18nProvider>
      <AuthProvider>
        <LoginForm />
      </AuthProvider>
    </I18nProvider>,
  );
  await act(async () => {});
}

describe("login page version (ADR 0009)", () => {
  it("shows the application version under the form", async () => {
    await renderLogin();
    const version = screen.getByText("Monkarr version dev");
    const form = document.querySelector("form")!;
    // Below the form: the version comes after it in the document.
    expect(form.compareDocumentPosition(version) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(form.contains(version)).toBe(false);
  });

  it("is translated in French", async () => {
    window.localStorage.setItem(LOCALE_STORAGE_KEY, "fr");
    await renderLogin();
    expect(screen.getByText("Monkarr, version dev")).toBeInTheDocument();
  });
});
