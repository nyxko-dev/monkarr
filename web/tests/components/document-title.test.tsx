import { render } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { DocumentTitle } from "@/components/document-title";

const nav = vi.hoisted(() => ({ pathname: "/login" }));
vi.mock("next/navigation", () => ({ usePathname: () => nav.pathname }));

beforeEach(() => {
  nav.pathname = "/login";
  document.title = "";
});

describe("document title", () => {
  it("is Monkarr as soon as a page is shown", () => {
    render(<DocumentTitle />);
    expect(document.title).toBe("Monkarr");
  });

  it("is set again right after a client-side navigation", () => {
    const view = render(<DocumentTitle />);
    document.title = ""; // what Next.js leaves while the new route's metadata streams in
    nav.pathname = "/grab";
    view.rerender(<DocumentTitle />);
    expect(document.title).toBe("Monkarr");
  });
});
