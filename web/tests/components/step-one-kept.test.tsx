/**
 * Step 1 of the search kept across pages (the provider of the authenticated layout, with the
 * real shell and search page; only the API and routing are faked).
 */
import * as React from "react";
import { act, fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AppShell } from "@/components/app-shell";
import { GrabPage } from "@/components/grab/grab-page";
import { GrabStateProvider, useGrabState } from "@/components/grab/grab-state-provider";
import type { ParseResponse } from "@/lib/api/types";

const endpoints = vi.hoisted(() => ({ parseText: vi.fn(), parseImage: vi.fn(), createQueueItem: vi.fn(), getSettings: vi.fn() }));
vi.mock("@/lib/api/endpoints", () => endpoints);

const nav = vi.hoisted(() => ({ path: "/grab" }));
vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
  usePathname: () => nav.path,
}));
vi.mock("@/components/account-menu", () => ({ AccountMenu: () => null }));

const PARSED: ParseResponse = {
  ocr_text: null,
  fields: {
    subject: "SUJET-FICTIF-EXEMPLE-000", title: null, groups: ["alt.binaries.example"],
    poster: null, post_age: null, post_date: "05.12.2025", post_timestamp: null, post_time: null,
    category_label: "Séries fictives", category_target: "sonarr", display_title: null,
    languages: null, source: "labels", warnings: [],
  },
};

/** The tree of the authenticated layout; `page` stands for the page shown in the shell. */
function App({ page }: { page: "grab" | "settings" }) {
  return (
    <GrabStateProvider>
      <AppShell>{page === "grab" ? <GrabPage /> : <p>Settings page</p>}</AppShell>
    </GrabStateProvider>
  );
}

function goTo(view: ReturnType<typeof render>, page: "grab" | "settings") {
  nav.path = page === "grab" ? "/grab" : "/settings";
  view.rerender(<App page={page} />);
}

function paste(text: string) {
  const event = new Event("paste", { bubbles: true, cancelable: true }) as Event & { clipboardData: unknown };
  event.clipboardData = { files: [], items: [], getData: (f: string) => (f === "text/plain" ? text : "") };
  act(() => {
    document.body.dispatchEvent(event);
  });
}

const forumText = () => document.getElementById("source-text") as HTMLTextAreaElement;

beforeEach(() => {
  Object.values(endpoints).forEach((m) => m.mockReset());
  endpoints.parseText.mockResolvedValue(PARSED);
  endpoints.getSettings.mockRejectedValue(new Error("unreadable"));
  nav.path = "/grab";
  window.localStorage.clear();
  window.sessionStorage.clear();
});

describe("step 1 kept across pages", () => {
  it("keeps the form values when the search page is left and shown again", async () => {
    const view = render(<App page="grab" />);
    paste("Nom à chercher dans les groupes : SUJET-FICTIF-EXEMPLE-000");
    await screen.findByDisplayValue("SUJET-FICTIF-EXEMPLE-000");
    goTo(view, "settings");
    expect(screen.queryByDisplayValue("SUJET-FICTIF-EXEMPLE-000")).toBeNull();
    goTo(view, "grab");
    expect(screen.getByDisplayValue("SUJET-FICTIF-EXEMPLE-000")).toBeInTheDocument();
  });

  it("keeps what the user typed by hand", async () => {
    const user = userEvent.setup();
    const view = render(<App page="grab" />);
    await user.click(screen.getByRole("button", { name: "Type the fields by hand" }));
    await user.type(screen.getByLabelText(/Release/, { selector: "input" }), "Ma.Release.Fictive");
    goTo(view, "settings");
    goTo(view, "grab");
    expect(screen.getByDisplayValue("Ma.Release.Fictive")).toBeInTheDocument();
  });

  it("keeps the raw source text panel", async () => {
    const view = render(<App page="grab" />);
    paste("TEXTE-BRUT-FICTIF");
    await screen.findByDisplayValue("SUJET-FICTIF-EXEMPLE-000");
    goTo(view, "settings");
    goTo(view, "grab");
    expect(screen.getByText("TEXTE-BRUT-FICTIF")).toBeInTheDocument();
  });

  it("keeps the forum text typed in the text area", async () => {
    const view = render(<App page="grab" />);
    fireEvent.change(forumText(), { target: { value: "Titre : Texte fictif" } });
    goTo(view, "settings");
    goTo(view, "grab");
    expect(forumText()).toHaveValue("Titre : Texte fictif");
  });

  it("keeps the parse warnings", async () => {
    endpoints.parseText.mockResolvedValue({ ...PARSED, fields: { ...PARSED.fields, warnings: ["category_unresolved"] } });
    const view = render(<App page="grab" />);
    paste("x");
    await screen.findByDisplayValue("SUJET-FICTIF-EXEMPLE-000");
    goTo(view, "settings");
    goTo(view, "grab");
    expect(screen.getByText("Unknown forum category: choose the destination manually.")).toBeInTheDocument();
  });

  it("keeps the Jump the queue switch", async () => {
    const user = userEvent.setup();
    const view = render(<App page="grab" />);
    await user.click(screen.getByRole("button", { name: "Type the fields by hand" }));
    await user.click(screen.getByRole("checkbox", { name: "Jump the queue" }));
    goTo(view, "settings");
    goTo(view, "grab");
    expect(screen.getByRole("checkbox", { name: "Jump the queue" })).toBeChecked();
  });

  it("does not reset step 1 when New search is clicked on the search page", async () => {
    const user = userEvent.setup();
    render(<App page="grab" />);
    paste("x");
    await screen.findByDisplayValue("SUJET-FICTIF-EXEMPLE-000");
    await user.click(screen.getByRole("link", { name: "New download" }));
    expect(screen.getByDisplayValue("SUJET-FICTIF-EXEMPLE-000")).toBeInTheDocument();
  });

  it("writes nothing of step 1 to the browser storage", async () => {
    const user = userEvent.setup();
    const view = render(<App page="grab" />);
    paste("x");
    await screen.findByDisplayValue("SUJET-FICTIF-EXEMPLE-000");
    await user.type(screen.getByLabelText(/Reference password/, { selector: "input" }), "pw-fictitious");
    goTo(view, "settings");
    expect(localStorage.length + sessionStorage.length).toBe(0);
  });

  it("revokes the screenshot preview URL when the whole area goes away, not before", async () => {
    const revoked = vi.fn();
    Object.assign(URL, { createObjectURL: vi.fn(() => "blob:fictive"), revokeObjectURL: revoked });
    endpoints.parseImage.mockResolvedValue({ ...PARSED, ocr_text: "OCR-FICTIF" });
    const probe: { state?: ReturnType<typeof useGrabState> } = {};
    function Probe() {
      const value = useGrabState();
      React.useEffect(() => {
        probe.state = value;
      });
      return null;
    }
    const view = render(
      <GrabStateProvider>
        <Probe />
      </GrabStateProvider>,
    );
    await act(async () => {
      await probe.state!.parse({ kind: "image", file: new File([new Uint8Array([1])], "s.png", { type: "image/png" }) });
    });
    expect(probe.state!.previewUrl).toBe("blob:fictive");
    expect(revoked).not.toHaveBeenCalled();
    view.unmount();
    expect(revoked).toHaveBeenCalledWith("blob:fictive");
  });
});
