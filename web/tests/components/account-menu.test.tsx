import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { AppShell } from "@/tests/support/harness";
import { AuthProvider } from "@/components/auth-provider";
import { LoginForm } from "@/components/login-form";
import { I18nProvider } from "@/lib/i18n/provider";
import { LOCALE_STORAGE_KEY } from "@/lib/i18n/translate";

const router = vi.hoisted(() => ({ replace: vi.fn(), push: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => router, usePathname: () => "/grab" }));

const json = (body: unknown, init: ResponseInit = {}) =>
  new Response(JSON.stringify(body), { headers: { "Content-Type": "application/json" }, ...init });

let fetchMock: ReturnType<typeof vi.fn>;
beforeEach(() => {
  window.localStorage.clear();
  router.replace.mockReset();
  fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    if (url === "/api/about") return json({ version: "v1.4.0", nzb_monkey_go_version: "v0.3.3" });
    if (url === "/api/auth/logout") return json({});
    return json({ authenticated: true, username: "admin", csrf_token: "t" });
  });
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => vi.unstubAllGlobals());

async function renderShell() {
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
  const trigger = await screen.findByRole("button", { name: /Account menu/ });
  return { user, trigger };
}

async function openMenu() {
  const ctx = await renderShell();
  await ctx.user.click(ctx.trigger);
  await screen.findByRole("menu");
  return ctx;
}

// Keyboard only: jsdom has no layout, so moving the pointer into a submenu closes it (the
// Radix pointer grace area needs real geometry); a browser keeps it open.
async function openLanguageSubmenu() {
  const ctx = await openMenu();
  screen.getByRole("menuitem", { name: /^Language/ }).focus();
  await ctx.user.keyboard("{ArrowRight}");
  await screen.findByRole("menuitemradio", { name: "English" });
  return ctx;
}

describe("account menu", () => {
  it("shows the user name on the trigger", async () => {
    const { trigger } = await renderShell();
    expect(trigger).toHaveTextContent("admin");
    expect(trigger).toHaveAttribute("aria-haspopup", "menu");
  });

  it("lives in the header", async () => {
    const { trigger } = await renderShell();
    expect(screen.getByRole("banner")).toContainElement(trigger);
  });

  it("lists the language choices as radio items reflecting the current language", async () => {
    await openLanguageSubmenu();
    expect(screen.getByRole("menuitemradio", { name: "English" })).toBeChecked();
    expect(screen.getByRole("menuitemradio", { name: "Français" })).not.toBeChecked();
  });

  it("has a Language entry that opens a submenu and names the current language", async () => {
    await openMenu();
    const entry = screen.getByRole("menuitem", { name: /^Language/ });
    expect(entry).toHaveAttribute("aria-haspopup", "menu");
    expect(entry).toHaveTextContent("English");
  });

  it("keeps the languages in the submenu, hidden until it opens", async () => {
    await openMenu();
    expect(screen.queryByRole("menuitemradio")).toBeNull();
  });

  it("opens the language submenu with a click", async () => {
    const { user } = await openMenu();
    await user.click(screen.getByRole("menuitem", { name: /^Language/ }));
    expect(await screen.findByRole("menuitemradio", { name: "Français" })).toBeInTheDocument();
  });

  it("does not contain the Settings link (it is in the side menu)", async () => {
    await openMenu();
    expect(screen.queryByRole("menuitem", { name: "Settings" })).toBeNull();
  });

  it("contains About and Sign out entries", async () => {
    await openMenu();
    expect(screen.getByRole("menuitem", { name: "About" })).toBeInTheDocument();
    expect(screen.getByRole("menuitem", { name: "Sign out" })).toBeInTheDocument();
  });

  it("shows the user name as a non-interactive label", async () => {
    await openMenu();
    expect(screen.queryByRole("menuitem", { name: "admin" })).toBeNull();
    expect(within_menu_text("admin")).toBe(true);
  });

  it("switches the language to French and persists it", async () => {
    const { user } = await openLanguageSubmenu();
    await waitFor(() => expect(screen.getByRole("menuitemradio", { name: "English" })).toHaveFocus());
    await user.keyboard("{ArrowDown}{Enter}");
    expect(document.documentElement.lang).toBe("fr");
    expect(window.localStorage.getItem(LOCALE_STORAGE_KEY)).toBe("fr");
    expect(screen.getByRole("link", { name: "Nouveau téléchargement" })).toBeInTheDocument();
  });

  it("opens the About dialog from the menu item", async () => {
    const { user } = await openMenu();
    await user.click(screen.getByRole("menuitem", { name: "About" }));
    expect(await screen.findByRole("dialog")).toBeInTheDocument();
    expect(await screen.findByTestId("app-version")).toHaveTextContent("v1.4.0");
  });

  it("keeps the About dialog open after the menu closed", async () => {
    const { user } = await openMenu();
    await user.click(screen.getByRole("menuitem", { name: "About" }));
    await screen.findByRole("dialog");
    await waitFor(() => expect(screen.queryByRole("menu")).toBeNull());
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });

  it("gives the focus back to the trigger when the About dialog closes", async () => {
    const { user, trigger } = await openMenu();
    await user.click(screen.getByRole("menuitem", { name: "About" }));
    await user.click(await screen.findByRole("button", { name: "Close" }));
    await waitFor(() => expect(trigger).toHaveFocus());
  });

  it("signs out through the menu item", async () => {
    const { user } = await openMenu();
    await user.click(screen.getByRole("menuitem", { name: "Sign out" }));
    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/login"));
    expect(fetchMock.mock.calls.some(([url]) => String(url) === "/api/auth/logout")).toBe(true);
  });

  it("opens with the keyboard", async () => {
    const { user, trigger } = await renderShell();
    trigger.focus();
    await user.keyboard("{Enter}");
    expect(await screen.findByRole("menu")).toBeInTheDocument();
  });

  it("translates the trigger label and the entries in French", async () => {
    window.localStorage.setItem(LOCALE_STORAGE_KEY, "fr");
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
    await user.click(await screen.findByRole("button", { name: "Menu du compte : admin" }));
    expect(screen.getByRole("menuitem", { name: "À propos" })).toBeInTheDocument();
    expect(screen.getByRole("menuitem", { name: "Se déconnecter" })).toBeInTheDocument();
  });
});

function within_menu_text(text: string): boolean {
  return Array.from(screen.getByRole("menu").querySelectorAll("[data-slot=dropdown-menu-label]")).some(
    (el) => el.textContent === text,
  );
}

describe("header without the account items", () => {
  it("has no standalone language picker, About or Sign out, and no Settings link in the header", async () => {
    await renderShell();
    expect(screen.queryByRole("group", { name: "Language" })).toBeNull();
    expect(screen.queryByRole("button", { name: "About" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Sign out" })).toBeNull();
    expect(screen.getByRole("banner")).not.toContainElement(screen.queryByRole("link", { name: "Settings" }));
  });

  it("keeps the search link", async () => {
    await renderShell();
    expect(screen.getByRole("link", { name: "New download" })).toHaveAttribute("href", "/grab");
  });
});

describe("login page", () => {
  it("keeps its own language picker and has no account menu", async () => {
    fetchMock.mockResolvedValue(json({ authenticated: false, username: null, csrf_token: null }));
    render(
      <I18nProvider>
        <AuthProvider>
          <LoginForm />
        </AuthProvider>
      </I18nProvider>,
    );
    expect(screen.getByRole("combobox", { name: "Language" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Account menu/ })).toBeNull();
    await act(async () => {});
  });
});
