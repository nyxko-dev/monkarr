import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { AppShell } from "@/tests/support/harness";
import { AuthProvider } from "@/components/auth-provider";
import { I18nProvider } from "@/lib/i18n/provider";

const router = vi.hoisted(() => ({ replace: vi.fn(), push: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => router, usePathname: () => "/grab" }));

const json = (body: unknown, init: ResponseInit = {}) =>
  new Response(JSON.stringify(body), { headers: { "Content-Type": "application/json" }, ...init });

let fetchMock: ReturnType<typeof vi.fn>;
beforeEach(() => {
  window.localStorage.clear();
  fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    if (url === "/api/auth/password") return json({ authenticated: true, username: "admin", csrf_token: "t2" });
    return json({ authenticated: true, username: "admin", csrf_token: "t" });
  });
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => vi.unstubAllGlobals());

async function openDialog() {
  const user = userEvent.setup();
  render(
    <I18nProvider>
      <AuthProvider>
        <AppShell>
          <p>content</p>
        </AppShell>
      </AuthProvider>
    </I18nProvider>,
  );
  await user.click(await screen.findByRole("button", { name: /Account menu/ }));
  await user.click(await screen.findByRole("menuitem", { name: "Change password" }));
  const dialog = await screen.findByRole("dialog", { name: "Change password" });
  return { user, dialog };
}

// 2026-12-12: the password change moved from Settings > Security to the account menu.
describe("change password from the account menu", () => {
  it("opens a Change password dialog from the account menu", async () => {
    const { dialog } = await openDialog();
    expect(dialog).toContainElement(screen.getByLabelText(/^Current password/));
  });

  it("states the 5 to 300 characters policy", async () => {
    const { dialog } = await openDialog();
    expect(dialog).toHaveTextContent("5 to 300 characters");
  });

  it("sends the change to the server", async () => {
    const { user } = await openDialog();
    await user.type(screen.getByLabelText(/^Current password/), "ancien-fictif");
    await user.type(screen.getByLabelText(/^New password/), "neuf5");
    await user.type(screen.getByLabelText(/^Confirm new password/), "neuf5");
    await user.click(screen.getByRole("button", { name: "Change password" }));
    await waitFor(() =>
      expect(fetchMock.mock.calls.some(([url]) => String(url) === "/api/auth/password")).toBe(true),
    );
    expect(await screen.findByText(/^Password changed/)).toBeInTheDocument();
  });
});
