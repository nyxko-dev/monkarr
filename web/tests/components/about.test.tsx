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
    fetchMock.mockResolvedValue(json({ version: "v1.4.0", nzb_monkey_go_version: "v0.5.0" }));
    render(<AboutDialog open onOpenChange={vi.fn()} />);
    expect(await screen.findByTestId("app-version")).toHaveTextContent("v1.4.0");
    expect(screen.getByText("v0.5.0")).toBeInTheDocument();
    expect(String(fetchMock.mock.calls[0]?.[0])).toBe("/api/about");
  });

  it("shows the author when the server declares one", async () => {
    fetchMock.mockResolvedValue(
      json({ version: "1.4.0", author: "Auteur Fictif", nzb_monkey_go_version: "v0.5.0" }),
    );
    render(<AboutDialog open onOpenChange={vi.fn()} />);
    expect(await screen.findByTestId("app-author")).toHaveTextContent("Auteur Fictif");
    expect(screen.getByText("Author")).toBeInTheDocument();
  });

  it("shows the author before the version", async () => {
    fetchMock.mockResolvedValue(
      json({ version: "1.4.0", author: "Auteur Fictif", nzb_monkey_go_version: "v0.5.0" }),
    );
    render(<AboutDialog open onOpenChange={vi.fn()} />);
    const author = await screen.findByTestId("app-author");
    const version = screen.getByTestId("app-version");
    expect(author.compareDocumentPosition(version) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("shows no author row when the server declares none", async () => {
    fetchMock.mockResolvedValue(json({ version: "dev", author: null, nzb_monkey_go_version: "v0.5.0" }));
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

describe("about dialog: source code and nzb-monkey-go (R21.4)", () => {
  const ready = async () => {
    fetchMock.mockResolvedValue(json({ version: "1.4.0", author: "Auteur Fictif", nzb_monkey_go_version: "v0.5.0" }));
    render(<AboutDialog open onOpenChange={vi.fn()} />);
    return screen.findByTestId("app-source");
  };

  it("links to the GitHub repository in a new tab", async () => {
    const link = await ready();
    expect(link).toHaveAttribute("href", "https://github.com/nyxko-dev/monkarr");
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
    // jsdom's name computation drops the space a browser keeps before the hidden text.
    expect(screen.getByRole("link", { name: /^github\.com\/nyxko-dev\/monkarr ?\(opens in a new tab\)$/, hidden: true })).toBe(link);
  });

  it("names the row Source code, after the version", async () => {
    const link = await ready();
    expect(screen.getByText("Source code")).toBeInTheDocument();
    const version = screen.getByTestId("app-version");
    expect(version.compareDocumentPosition(link) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("separates nzb-monkey-go from the application rows", async () => {
    const link = await ready();
    const separator = screen.getByTestId("about-separator");
    const nzbMonkey = screen.getByTestId("nzb-monkey-go-version");
    expect(link.compareDocumentPosition(separator) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(separator.compareDocumentPosition(nzbMonkey) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(nzbMonkey).toHaveTextContent("v0.5.0");
  });

  it("links the nzb-monkey-go version to its GitHub repository in a new tab", async () => {
    await ready();
    const link = screen.getByTestId("nzb-monkey-go-version");
    expect(link.tagName).toBe("A");
    expect(link).toHaveAttribute("href", "https://github.com/Tensai75/nzb-monkey-go");
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
    expect(screen.getByRole("link", { name: /^v0\.5\.0 ?\(opens in a new tab\)$/, hidden: true })).toBe(link);
  });
});
