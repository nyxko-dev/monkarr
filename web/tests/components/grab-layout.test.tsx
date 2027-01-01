import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { GrabPage } from "@/tests/support/harness";
import { I18nProvider } from "@/lib/i18n/provider";
import { LOCALE_STORAGE_KEY } from "@/lib/i18n/translate";

vi.mock("@/lib/api/endpoints", () => ({ parseText: vi.fn(), parseImage: vi.fn(), createQueueItem: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), usePathname: () => "/grab" }));

beforeEach(() => window.localStorage.clear());

const part = (name: string) => document.querySelector<HTMLElement>(`section[data-part="${name}"]`)!;

describe("new download page wording", () => {
  it("titles the page New download", () => {
    render(<GrabPage />);
    expect(screen.getByRole("heading", { level: 1, name: "New download" })).toBeInTheDocument();
  });

  it("explains under the title that the request joins the queue and goes to NZBGet", () => {
    render(<GrabPage />);
    expect(screen.getByText(/The request joins the queue: Monkarr searches the post live, directly in the Usenet groups/)).toBeInTheDocument();
  });

  it("names the two parts Source and Post details", () => {
    render(<GrabPage />);
    const stepper = screen.getByRole("navigation", { name: "Steps of the new download" });
    expect(within(stepper).getByRole("button", { name: /^Source/ })).toBeInTheDocument();
    expect(within(stepper).getByRole("button", { name: /^Post details/ })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Source" })).toBeInTheDocument();
  });

  it("offers the Add to queue action", async () => {
    const user = userEvent.setup();
    render(<GrabPage />);
    await user.click(screen.getByRole("button", { name: "Type the fields by hand" }));
    expect(screen.getByRole("button", { name: "Add to queue" })).toBeInTheDocument();
  });

  it("explains the page in French", () => {
    window.localStorage.setItem(LOCALE_STORAGE_KEY, "fr");
    render(
      <I18nProvider>
        <GrabPage />
      </I18nProvider>,
    );
    expect(screen.getByRole("heading", { level: 1, name: "Nouveau téléchargement" })).toBeInTheDocument();
    expect(screen.getByText(/La demande rejoint la file d’attente/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Détails du post/ })).toBeInTheDocument();
  });
});

describe("new download page layout", () => {
  it("numbers the parts 1 and 2 in the stepper", () => {
    render(<GrabPage />);
    const stepper = screen.getByRole("navigation", { name: "Steps of the new download" });
    expect(within(stepper).getAllByTestId("step-badge").map((badge) => badge.textContent)).toEqual(["1", "2"]);
  });

  it("draws the source on a muted panel", () => {
    render(<GrabPage />);
    expect(part("source")).toHaveClass("rounded-xl", "border", "bg-muted/40");
  });

  it("draws the post details on a card edged with the primary colour", () => {
    render(<GrabPage />);
    expect(part("details")).toHaveClass("rounded-xl", "bg-card", "border-primary/50");
  });

  it("hides the step numbers from screen readers", () => {
    render(<GrabPage />);
    for (const badge of screen.getAllByTestId("step-badge")) expect(badge).toHaveAttribute("aria-hidden", "true");
  });
});
