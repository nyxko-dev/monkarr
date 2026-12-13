import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AppShell } from "@/components/app-shell";
import { I18nProvider } from "@/lib/i18n/provider";

const path = vi.hoisted(() => ({ current: "/grab" }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), usePathname: () => path.current }));
vi.mock("@/components/account-menu", () => ({ AccountMenu: () => null }));

function renderShell() {
  return render(
    <AppShell>
      <p>content</p>
    </AppShell>,
  );
}

const menuButton = () => screen.getByRole("button", { name: "Open the menu" });
const sidebar = () => screen.getByRole("complementary", { name: "Side menu" });

beforeEach(() => {
  path.current = "/grab";
  window.localStorage.clear();
});

describe("side menu", () => {
  it("holds the navigation, outside the top bar", () => {
    renderShell();
    const nav = screen.getByRole("navigation", { name: "Main navigation" });
    expect(sidebar()).toContainElement(nav);
    expect(screen.getByRole("banner")).not.toContainElement(nav);
  });

  it("lists the search, RSS feeds, Queue and Settings links in this order", () => {
    renderShell();
    const links = Array.from(sidebar().querySelectorAll("a"));
    expect(links.map((link) => link.getAttribute("href"))).toEqual(["/grab", "/feeds", "/queue", "/settings"]);
  });

  it("puts Settings at the bottom of the menu", () => {
    renderShell();
    expect(screen.getByRole("link", { name: "Settings" })).toHaveClass("mt-auto");
    expect(screen.getByRole("navigation", { name: "Main navigation" })).toHaveClass("flex-1", "flex-col");
  });

  it("marks Settings as the current page on the settings page", () => {
    path.current = "/settings";
    renderShell();
    expect(screen.getByRole("link", { name: "Settings" })).toHaveAttribute("aria-current", "page");
  });

  it("is always shown on large screens, below the top bar", () => {
    renderShell();
    expect(sidebar()).toHaveClass("lg:flex", "lg:sticky", "lg:top-16");
  });

  it("is hidden on small screens until the menu button is used", () => {
    renderShell();
    expect(sidebar()).toHaveClass("hidden");
    expect(menuButton()).toHaveAttribute("aria-expanded", "false");
    expect(menuButton()).toHaveAttribute("aria-controls", sidebar().id);
  });

  it("hides the menu button on large screens", () => {
    renderShell();
    expect(menuButton()).toHaveClass("lg:hidden");
  });
});

describe("side menu drawer (small screens)", () => {
  it("opens over the page and moves the focus to the first link", async () => {
    const user = userEvent.setup();
    renderShell();
    await user.click(menuButton());
    expect(sidebar()).toHaveAttribute("data-state", "open");
    expect(sidebar()).toHaveClass("fixed");
    expect(screen.getByRole("button", { name: "Close the menu", expanded: true })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "New download" })).toHaveFocus();
  });

  it("makes the page behind it inert while open", async () => {
    const user = userEvent.setup();
    renderShell();
    await user.click(menuButton());
    expect(screen.getByText("content").closest("main")).toHaveAttribute("inert");
  });

  it("closes with Escape and gives the focus back to the menu button", async () => {
    const user = userEvent.setup();
    renderShell();
    await user.click(menuButton());
    await user.keyboard("{Escape}");
    expect(sidebar()).toHaveAttribute("data-state", "closed");
    expect(menuButton()).toHaveFocus();
  });

  it("closes when the backdrop is clicked", async () => {
    const user = userEvent.setup();
    renderShell();
    await user.click(menuButton());
    await user.click(screen.getByTestId("sidebar-backdrop"));
    expect(sidebar()).toHaveAttribute("data-state", "closed");
  });

  it("closes with its close button", async () => {
    const user = userEvent.setup();
    renderShell();
    await user.click(menuButton());
    const close = screen.getAllByRole("button", { name: "Close the menu" }).find((button) => sidebar().contains(button));
    await user.click(close!);
    expect(sidebar()).toHaveAttribute("data-state", "closed");
  });

  it("closes when a link is followed", async () => {
    const user = userEvent.setup();
    renderShell();
    await user.click(menuButton());
    await user.click(screen.getByRole("link", { name: "RSS feeds" }));
    expect(sidebar()).toHaveAttribute("data-state", "closed");
  });

  it("closes when the page changes", async () => {
    const user = userEvent.setup();
    const view = renderShell();
    await user.click(menuButton());
    path.current = "/queue";
    view.rerender(
      <AppShell>
        <p>content</p>
      </AppShell>,
    );
    expect(sidebar()).toHaveAttribute("data-state", "closed");
  });
});

describe("side menu in French", () => {
  it("translates the menu button and the landmark", () => {
    window.localStorage.setItem("monkarr.locale", "fr");
    render(
      <I18nProvider>
        <AppShell>
          <p>contenu</p>
        </AppShell>
      </I18nProvider>,
    );
    expect(screen.getByRole("button", { name: "Ouvrir le menu" })).toBeInTheDocument();
    expect(screen.getByRole("complementary", { name: "Menu latéral" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Paramètres" })).toHaveAttribute("href", "/settings");
  });
});

describe("search link", () => {
  it("is always labelled New search and goes to the search page, whatever the page", () => {
    path.current = "/queue";
    renderShell();
    expect(screen.getByRole("link", { name: "New download" })).toHaveAttribute("href", "/grab");
  });

  it("only shows step 1 when clicked on the search page (no confirmation, no reset)", async () => {
    const user = userEvent.setup();
    renderShell();
    await user.click(screen.getByRole("link", { name: "New download" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getByRole("link", { name: "New download" })).toHaveAttribute("aria-current", "page");
  });
});

describe("brand link", () => {
  it("leads the logo and the name to the search page", () => {
    path.current = "/settings";
    renderShell();
    const brand = screen.getByRole("link", { name: "Monkarr" });
    expect(brand).toHaveAttribute("href", "/grab");
  });

  it("makes the logo part of the same link", () => {
    renderShell();
    const brand = screen.getByRole("link", { name: "Monkarr" });
    expect(brand.querySelector('img[src="/brand/logo-256.webp"]')).not.toBeNull();
  });
});
