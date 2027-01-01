import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { AppShell } from "@/tests/support/harness";
import { CategoriesTab } from "@/components/settings/categories-tab";
import { LoginForm } from "@/components/login-form";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
  usePathname: () => "/grab",
}));
vi.mock("@/components/auth-provider", () => ({
  useAuth: () => ({ state: { status: "authenticated", username: "admin" }, signedOut: vi.fn(), signedIn: vi.fn() }),
}));
vi.mock("@/lib/api/endpoints", () => ({ logout: vi.fn(), updateSettings: vi.fn(), getAbout: vi.fn(), login: vi.fn() }));

describe("full width layout", () => {
  it("has no max-width container in the application shell", () => {
    const { container } = render(
      <AppShell>
        <p>content</p>
      </AppShell>,
    );
    expect(container.innerHTML).not.toMatch(/max-w-/);
  });

  it("gives the category pattern field the flexible column of the rule row", () => {
    render(
      <CategoriesTab
        settings={{ sonarr_category: "tv", radarr_category: "movies", rules: [{ pattern: "*Séries*", target: "sonarr", nzbget_category: null }] }}
        onSaved={vi.fn()}
      />,
    );
    const row = screen.getByLabelText(/Forum pattern of rule 1|pattern/i).closest("li")?.firstElementChild;
    expect(row?.className).toContain("md:grid-cols-[minmax(0,1fr)_9rem_minmax(0,14rem)_auto]");
  });

  it("keeps the login form centered with a bounded width", () => {
    render(<LoginForm />);
    const main = screen.getByRole("main");
    expect(main.className).toContain("mx-auto");
    expect(main.className).toContain("max-w-md");
  });
});

describe("top bar", () => {
  it("stays fixed at the top of the page while scrolling", () => {
    render(
      <AppShell>
        <p>content</p>
      </AppShell>,
    );
    expect(screen.getByRole("banner")).toHaveClass("sticky", "top-0");
  });

  it("stays above the page content", () => {
    render(
      <AppShell>
        <p>content</p>
      </AppShell>,
    );
    expect(screen.getByRole("banner")).toHaveClass("z-40");
  });
});

describe("content security policy", () => {
  it("never uses inline style attributes in components (blocked by style-src 'self')", async () => {
    const { readdirSync, readFileSync, statSync } = await import("node:fs");
    const { join } = await import("node:path");
    const offenders: string[] = [];
    const walk = (dir: string) => {
      for (const name of readdirSync(dir)) {
        const path = join(dir, name);
        if (statSync(path).isDirectory()) walk(path);
        else if (path.endsWith(".tsx") && /style=\{\{/.test(readFileSync(path, "utf8"))) offenders.push(path);
      }
    };
    walk(join(process.cwd(), "components"));
    walk(join(process.cwd(), "app"));
    expect(offenders).toEqual([]);
  });
});
