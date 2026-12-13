import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AppShell } from "@/components/app-shell";
import { QueueProvider } from "@/components/queue/queue-provider";
import type { QueueItem, QueueStatus } from "@/lib/api/types";

const endpoints = vi.hoisted(() => ({ getQueue: vi.fn() }));
vi.mock("@/lib/api/endpoints", () => endpoints);

const path = vi.hoisted(() => ({ current: "/grab" }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), usePathname: () => path.current }));
vi.mock("@/components/account-menu", () => ({ AccountMenu: () => null }));

const item = (id: number, status: QueueStatus) => ({ id, status }) as QueueItem;

function renderShell() {
  return render(
    <QueueProvider>
      <AppShell>
        <p>content</p>
      </AppShell>
    </QueueProvider>,
  );
}

beforeEach(() => {
  endpoints.getQueue.mockReset();
  path.current = "/grab";
});

describe("top bar navigation", () => {
  it("keeps the search link first, then RSS feeds, Queue and Settings", async () => {
    endpoints.getQueue.mockResolvedValue({ items: [] });
    renderShell();
    const links = screen.getAllByRole("link").filter((link) => link.closest("nav"));
    expect(links.map((link) => link.getAttribute("href"))).toEqual(["/grab", "/feeds", "/queue", "/settings"]);
    expect(screen.getByRole("link", { name: "RSS feeds" })).toBeInTheDocument();
  });

  it("marks the current page", async () => {
    endpoints.getQueue.mockResolvedValue({ items: [] });
    path.current = "/feeds";
    renderShell();
    expect(screen.getByRole("link", { name: "RSS feeds" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("link", { name: "Queue" })).not.toHaveAttribute("aria-current");
  });

  it("shows no badge when nothing is active", async () => {
    endpoints.getQueue.mockResolvedValue({ items: [item(1, "sent_to_nzbget"), item(2, "error")] });
    renderShell();
    await waitFor(() => expect(endpoints.getQueue).toHaveBeenCalled());
    expect(screen.queryByTestId("queue-badge")).toBeNull();
    expect(screen.getByRole("link", { name: "Queue" })).toBeInTheDocument();
  });

  it("counts queued, searching and sending items on the Queue link, accessibly", async () => {
    endpoints.getQueue.mockResolvedValue({
      items: [item(1, "queued"), item(2, "searching"), item(3, "sending"), item(4, "error"), item(5, "sent_to_nzbget")],
    });
    renderShell();
    expect(await screen.findByTestId("queue-badge")).toHaveTextContent("3");
    expect(screen.getByRole("link", { name: "Queue, 3 active" })).toHaveAttribute("href", "/queue");
  });

  it("does not break when the queue cannot be read", async () => {
    endpoints.getQueue.mockRejectedValue(new Error("down"));
    renderShell();
    await waitFor(() => expect(endpoints.getQueue).toHaveBeenCalled());
    expect(screen.getByRole("link", { name: "Queue" })).toBeInTheDocument();
  });
});
