import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { GrabPage } from "@/tests/support/harness";
import { ApiError } from "@/lib/api/client";
import type { ParseResponse } from "@/lib/api/types";

const endpoints = vi.hoisted(() => ({ parseText: vi.fn(), parseImage: vi.fn(), createQueueItem: vi.fn(), getSettings: vi.fn() }));
vi.mock("@/lib/api/endpoints", () => endpoints);

const router = vi.hoisted(() => ({ push: vi.fn(), replace: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => router, usePathname: () => "/grab" }));

const PARSED: ParseResponse = {
  ocr_text: null,
  fields: {
    subject: "SUJET-FICTIF-EXEMPLE-000", title: "Release.Fictive.2025", groups: ["alt.binaries.example"],
    poster: null, post_age: null, post_date: "05.12.2025", post_timestamp: null, post_time: null,
    category_label: "Séries fictives", category_target: "sonarr", display_title: null,
    languages: null, source: "labels", warnings: [],
  },
};

function paste(text: string) {
  const event = new Event("paste", { bubbles: true, cancelable: true }) as Event & { clipboardData: unknown };
  event.clipboardData = { files: [], items: [], getData: (f: string) => (f === "text/plain" ? text : "") };
  document.body.dispatchEvent(event);
}

async function prefilled() {
  endpoints.parseText.mockResolvedValue(PARSED);
  const user = userEvent.setup();
  render(<GrabPage />);
  paste("forum text");
  await screen.findByDisplayValue("SUJET-FICTIF-EXEMPLE-000");
  return user;
}

const launchButton = () => screen.getByRole("button", { name: "Add to queue" });
const prioritySwitch = () => screen.getByRole("checkbox", { name: "Jump the queue" });

beforeEach(() => {
  Object.values(endpoints).forEach((m) => m.mockReset());
  router.push.mockReset();
  endpoints.getSettings.mockRejectedValue(new Error("unreadable"));
  endpoints.createQueueItem.mockResolvedValue({ id: 12 });
});

describe("Jump the queue switch", () => {
  it("is off by default", async () => {
    await prefilled();
    expect(prioritySwitch()).not.toBeChecked();
  });

  it("explains itself with an accessible hint", async () => {
    await prefilled();
    expect(prioritySwitch()).toHaveAccessibleDescription(/right after the one in progress/);
  });

  it("sends priority false when left off", async () => {
    const user = await prefilled();
    await user.click(launchButton());
    await waitFor(() => expect(endpoints.createQueueItem).toHaveBeenCalled());
    expect(endpoints.createQueueItem.mock.calls[0]![0].priority).toBe(false);
  });

  it("sends priority true when switched on", async () => {
    const user = await prefilled();
    await user.click(prioritySwitch());
    expect(prioritySwitch()).toBeChecked();
    await user.click(launchButton());
    await waitFor(() => expect(endpoints.createQueueItem).toHaveBeenCalled());
    expect(endpoints.createQueueItem.mock.calls[0]![0].priority).toBe(true);
  });

  it("goes back to off after a launch", async () => {
    const user = await prefilled();
    await user.click(prioritySwitch());
    await user.click(launchButton());
    await waitFor(() => expect(router.push).toHaveBeenCalled());
    await user.click(screen.getByRole("button", { name: "Type the fields by hand" }));
    expect(prioritySwitch()).not.toBeChecked();
  });
});

describe("launch", () => {
  it("posts the search fields to the queue", async () => {
    const user = await prefilled();
    await user.type(screen.getByLabelText(/Reference password/, { selector: "input" }), "pw-fictitious");
    await user.click(launchButton());
    await waitFor(() => expect(endpoints.createQueueItem).toHaveBeenCalledTimes(1));
    expect(endpoints.createQueueItem.mock.calls[0]![0]).toEqual({
      subject: "SUJET-FICTIF-EXEMPLE-000",
      title: "Release.Fictive.2025",
      groups: ["alt.binaries.example"],
      reference_password: "pw-fictitious",
      post_date: "05.12.2025",
      category_target: "sonarr",
      category_label: "Séries fictives",
      priority: false,
    });
  });

  it("opens the Queue page on the new entry", async () => {
    const user = await prefilled();
    await user.click(launchButton());
    await waitFor(() => expect(router.push).toHaveBeenCalledWith("/queue?item=12"));
  });

  it("clears step 1 once the entry is created", async () => {
    const user = await prefilled();
    await user.type(screen.getByLabelText(/Reference password/, { selector: "input" }), "pw-fictitious");
    await user.click(launchButton());
    await waitFor(() => expect(router.push).toHaveBeenCalled());
    // The details close with the form (ADR 0018): back to step 1, nothing of the entry left.
    expect(screen.queryByLabelText(/Subject to search/)).toBeNull();
    expect(screen.queryByLabelText("Raw source text")).toBeNull();
    await user.click(screen.getByRole("button", { name: "Type the fields by hand" }));
    expect(screen.getByLabelText(/Subject to search/)).toHaveValue("");
    expect(screen.getByLabelText(/Reference password/, { selector: "input" })).toHaveValue("");
  });

  it("keeps step 1 and stays on the page when the launch fails", async () => {
    endpoints.createQueueItem.mockRejectedValue(new ApiError(500, "internal_error", "x"));
    const user = await prefilled();
    await user.click(launchButton());
    await screen.findByRole("alert");
    expect(router.push).not.toHaveBeenCalled();
    expect(screen.getByDisplayValue("SUJET-FICTIF-EXEMPLE-000")).toBeInTheDocument();
  });

  it("shows no search progress, review or download step on the page", async () => {
    await prefilled();
    expect(screen.queryByRole("navigation", { name: "Steps" })).toBeNull();
    expect(screen.queryByText("Review before sending")).toBeNull();
  });

  it("does not store the reference password in web storage", async () => {
    const user = await prefilled();
    await user.type(screen.getByLabelText(/Reference password/, { selector: "input" }), "pw-fictitious");
    await user.click(launchButton());
    await waitFor(() => expect(router.push).toHaveBeenCalled());
    expect(localStorage.length + sessionStorage.length).toBe(0);
  });
});

describe("launch refusals", () => {
  it("locates a 422 on the fields", async () => {
    endpoints.createQueueItem.mockRejectedValue(
      new ApiError(422, "validation_error", "m", {
        details: [{ loc: ["body", "post_date"], type: "value_error", msg: "Value error, post date must be a valid DD.MM.YYYY date" }],
      }),
    );
    const user = await prefilled();
    await user.click(launchButton());
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(/Some values are invalid/);
    expect(alert).toHaveTextContent(/Post date/);
  });

  it.each([
    ["usenet_not_configured", /The Usenet provider is not configured/],
    ["client_not_configured", /The download client is not configured/],
  ])("explains a 409 %s with a link to Settings", async (code, text) => {
    endpoints.createQueueItem.mockRejectedValue(new ApiError(409, code, "x"));
    const user = await prefilled();
    await user.click(launchButton());
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(text);
    expect(screen.getByRole("link", { name: "Open Settings" })).toHaveAttribute("href", "/settings");
    expect(router.push).not.toHaveBeenCalled();
  });

  it("offers no Settings link for another error", async () => {
    endpoints.createQueueItem.mockRejectedValue(new ApiError(500, "internal_error", "x"));
    const user = await prefilled();
    await user.click(launchButton());
    await screen.findByRole("alert");
    expect(screen.queryByRole("link", { name: "Open Settings" })).toBeNull();
  });

  it("keeps Launch disabled while the form is incomplete", async () => {
    const user = userEvent.setup();
    render(<GrabPage />);
    await user.click(screen.getByRole("button", { name: "Type the fields by hand" }));
    expect(launchButton()).toBeDisabled();
  });
});
