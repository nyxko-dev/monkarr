import { render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { AboutDialog } from "@/components/about-dialog";

const json = (body: unknown, init: ResponseInit = {}) =>
  new Response(JSON.stringify(body), { headers: { "Content-Type": "application/json" }, ...init });

let fetchMock: ReturnType<typeof vi.fn>;
beforeEach(() => {
  fetchMock = vi.fn();
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => vi.unstubAllGlobals());

describe("about dialog", () => {
  it("does not call the API while closed", () => {
    render(<AboutDialog open={false} onOpenChange={vi.fn()} />);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("shows the application and nzb-monkey-go versions from /api/about", async () => {
    fetchMock.mockResolvedValue(json({ version: "v1.4.0", nzb_monkey_go_version: "v0.3.3" }));
    render(<AboutDialog open onOpenChange={vi.fn()} />);
    expect(await screen.findByTestId("app-version")).toHaveTextContent("v1.4.0");
    expect(screen.getByText("v0.3.3")).toBeInTheDocument();
    expect(String(fetchMock.mock.calls[0]?.[0])).toBe("/api/about");
  });

  it("shows the author when the server declares one", async () => {
    fetchMock.mockResolvedValue(
      json({ version: "1.4.0", author: "Auteur Fictif", nzb_monkey_go_version: "v0.3.3" }),
    );
    render(<AboutDialog open onOpenChange={vi.fn()} />);
    expect(await screen.findByTestId("app-author")).toHaveTextContent("Auteur Fictif");
    expect(screen.getByText("Author")).toBeInTheDocument();
  });

  it("shows the author before the version", async () => {
    fetchMock.mockResolvedValue(
      json({ version: "1.4.0", author: "Auteur Fictif", nzb_monkey_go_version: "v0.3.3" }),
    );
    render(<AboutDialog open onOpenChange={vi.fn()} />);
    const author = await screen.findByTestId("app-author");
    const version = screen.getByTestId("app-version");
    expect(author.compareDocumentPosition(version) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("shows no author row when the server declares none", async () => {
    fetchMock.mockResolvedValue(json({ version: "dev", author: null, nzb_monkey_go_version: "v0.3.3" }));
    render(<AboutDialog open onOpenChange={vi.fn()} />);
    await screen.findByTestId("app-version");
    expect(screen.queryByTestId("app-author")).toBeNull();
  });

  it("shows an error message when the version cannot be loaded", async () => {
    fetchMock.mockResolvedValue(json({ error: { code: "internal", message: "x" } }, { status: 500 }));
    render(<AboutDialog open onOpenChange={vi.fn()} />);
    expect(await screen.findByText("Unable to retrieve the version.")).toBeInTheDocument();
  });
});
