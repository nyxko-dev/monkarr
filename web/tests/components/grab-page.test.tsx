import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { GrabPage } from "@/tests/support/harness";
import { ApiError } from "@/lib/api/client";
import type { ParseResponse } from "@/lib/api/types";

const endpoints = vi.hoisted(() => ({
  parseText: vi.fn(),
  parseImage: vi.fn(),
  createQueueItem: vi.fn(),
}));
vi.mock("@/lib/api/endpoints", () => endpoints);

const router = vi.hoisted(() => ({ push: vi.fn(), replace: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => router, usePathname: () => "/grab" }));

const todayMinus = () => "01.01.2020";

const PARSED: ParseResponse = {
  ocr_text: null,
  fields: {
    subject: "SUJET-FICTIF-EXEMPLE-000", title: null, groups: ["alt.binaries.example"],
    poster: "poster@example.invalid", post_age: "41 jours, 07h00m", post_date: "05.12.2025", post_timestamp: null, post_time: null,
    category_label: "Séries fictives", category_target: "sonarr", display_title: null,
    languages: null, source: "labels", warnings: ["category_unresolved"],
  },
};

function paste(data: { text?: string; files?: File[] }) {
  const event = new Event("paste", { bubbles: true, cancelable: true }) as Event & { clipboardData: unknown };
  event.clipboardData = {
    files: data.files ?? [],
    items: [],
    getData: (f: string) => (f === "text/plain" ? (data.text ?? "") : ""),
  };
  document.body.dispatchEvent(event);
  return event;
}

beforeEach(() => {
  Object.values(endpoints).forEach((m) => m.mockReset());
  router.push.mockReset();
});

describe("paste routing", () => {
  it("sends pasted text to the JSON parse route", async () => {
    endpoints.parseText.mockResolvedValue(PARSED);
    render(<GrabPage />);
    const event = paste({ text: "Release : X" });
    expect(event.defaultPrevented).toBe(true);
    await waitFor(() => expect(endpoints.parseText).toHaveBeenCalledWith("Release : X"));
    expect(endpoints.parseImage).not.toHaveBeenCalled();
    expect(await screen.findByDisplayValue("SUJET-FICTIF-EXEMPLE-000")).toBeInTheDocument();
  });

  it("sends a pasted image to the multipart parse route", async () => {
    endpoints.parseImage.mockResolvedValue({ ...PARSED, ocr_text: "texte ocr brut" });
    URL.createObjectURL = vi.fn(() => "blob:fake");
    URL.revokeObjectURL = vi.fn();
    render(<GrabPage />);
    const file = new File([new Uint8Array([1])], "s.png", { type: "image/png" });
    paste({ files: [file] });
    await waitFor(() => expect(endpoints.parseImage).toHaveBeenCalledWith(file));
    expect(endpoints.parseText).not.toHaveBeenCalled();
    expect(await screen.findByText("texte ocr brut")).toBeInTheDocument();
  });

  it("maps an OCR error code to an English message", async () => {
    endpoints.parseImage.mockRejectedValue(new ApiError(503, "ocr_unavailable", "x"));
    render(<GrabPage />);
    paste({ files: [new File([new Uint8Array([1])], "s.png", { type: "image/png" })] });
    expect(await screen.findByText(/OCR engine is not available/)).toBeInTheDocument();
  });

  it("shows the raw source text as plain text, never as HTML", async () => {
    endpoints.parseText.mockResolvedValue(PARSED);
    render(<GrabPage />);
    paste({ text: "<img src=x onerror=alert(1)> Release" });
    const pre = await screen.findByLabelText("Raw source text");
    expect(pre.textContent).toContain("<img src=x onerror=alert(1)>");
    expect(pre.querySelector("img")).toBeNull();
  });
});

describe("form prefill and launch", () => {
  async function prefilled() {
    endpoints.parseText.mockResolvedValue(PARSED);
    const user = userEvent.setup();
    render(<GrabPage />);
    paste({ text: "x" });
    await screen.findByDisplayValue("SUJET-FICTIF-EXEMPLE-000");
    return user;
  }

  it("never prefills the reference password", async () => {
    await prefilled();
    expect(screen.getByLabelText(/Reference password/, { selector: "input" })).toHaveValue("");
  });

  it("shows the post age next to the date and the parser warnings", async () => {
    await prefilled();
    expect(screen.getByText("Post age: 41 jours, 07h00m → 05.12.2025")).toBeInTheDocument();
    expect(screen.getByText(/Unknown forum category/)).toBeInTheDocument();
  });

  it("does not mark the reference password as required", async () => {
    await prefilled();
    const input = screen.getByLabelText(/Reference password/, { selector: "input" });
    expect(input).not.toHaveAttribute("aria-required");
    expect(screen.queryByText(/To complete or fix:.*reference password/)).toBeNull();
  });

  it("enables Launch without any password", async () => {
    await prefilled();
    expect(screen.getByRole("button", { name: "Add to queue" })).toBeEnabled();
  });

  it("sends no reference_password field when the password is empty", async () => {
    endpoints.createQueueItem.mockResolvedValue({ id: 7 });
    const user = await prefilled();
    await user.click(screen.getByRole("button", { name: "Add to queue" }));
    await waitFor(() => expect(router.push).toHaveBeenCalledWith("/queue?item=7"));
    expect(endpoints.createQueueItem.mock.calls[0]![0]).not.toHaveProperty("reference_password");
  });

  it("keeps Launch disabled while the post date is invalid", async () => {
    const user = await prefilled();
    await user.type(screen.getByLabelText(/Reference password/, { selector: "input" }), "pw");
    const date = screen.getByLabelText(/Post date/);
    await user.clear(date);
    await user.type(date, "31.02.2025");
    expect(screen.getByRole("button", { name: "Add to queue" })).toBeDisabled();
    await user.clear(date);
    await user.type(date, todayMinus());
    expect(screen.getByRole("button", { name: "Add to queue" })).toBeEnabled();
  });

  it("clears the password from the state once the run is accepted, and sends the poster", async () => {
    endpoints.createQueueItem.mockResolvedValue({ id: 7 });
    const user = await prefilled();
    const pw = screen.getByLabelText(/Reference password/, { selector: "input" });
    await user.type(pw, "pw-fictitious");
    await user.click(screen.getByRole("button", { name: "Add to queue" }));
    await waitFor(() => expect(router.push).toHaveBeenCalledWith("/queue?item=7"));
    const body = endpoints.createQueueItem.mock.calls[0]![0];
    expect(body.reference_password).toBe("pw-fictitious");
    expect(body.poster).toBe("poster@example.invalid");
    expect(body.category_label).toBe("Séries fictives");
    // The details close with the form (ADR 0018): the typed password is gone from the page.
    await waitFor(() => expect(screen.queryByDisplayValue("pw-fictitious")).toBeNull());
    expect(pw).not.toBeInTheDocument();
  });

  it("shows server validation details understandably and keeps the password", async () => {
    endpoints.createQueueItem.mockRejectedValue(
      new ApiError(422, "validation_error", "m", {
        details: [{ loc: ["body", "post_date"], type: "value_error", msg: "Value error, post date must be a valid DD.MM.YYYY date" }],
      }),
    );
    const user = await prefilled();
    const pw = screen.getByLabelText(/Reference password/, { selector: "input" });
    await user.type(pw, "pw-fictitious");
    await user.click(screen.getByRole("button", { name: "Add to queue" }));
    const alert = await screen.findByText(/Some values are invalid/);
    expect(within(alert.closest("[data-slot=alert]") as HTMLElement).getByText(/Post date/)).toBeInTheDocument();
    expect(pw).toHaveValue("pw-fictitious");
  });

  it("clears an earlier password when a new source replaces the old one", async () => {
    const user = await prefilled();
    const pw = screen.getByLabelText(/Reference password/, { selector: "input" });
    await user.type(pw, "old-pw");
    paste({ text: "other" });
    await waitFor(() => expect(endpoints.parseText).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(pw).toHaveValue(""));
  });

  it("toggles the reveal of the password for proofreading", async () => {
    const user = await prefilled();
    const pw = screen.getByLabelText(/Reference password/, { selector: "input" });
    expect(pw).toHaveAttribute("type", "password");
    await user.type(pw, "abc");
    await user.click(screen.getByRole("button", { name: /Show password/ }));
    expect(pw).toHaveAttribute("type", "text");
  });

  it("does not store anything in web storage", async () => {
    const user = await prefilled();
    await user.type(screen.getByLabelText(/Reference password/, { selector: "input" }), "pw");
    expect(localStorage.length + sessionStorage.length).toBe(0);
  });
});

describe("post time", () => {
  const withFields = (extra: Partial<ParseResponse["fields"]>): ParseResponse => ({
    ...PARSED,
    fields: { ...PARSED.fields, ...extra },
  });
  async function parsed(response: ParseResponse) {
    endpoints.parseText.mockResolvedValue(response);
    const user = userEvent.setup();
    render(<GrabPage />);
    paste({ text: "x" });
    await screen.findByDisplayValue("SUJET-FICTIF-EXEMPLE-000");
    return user;
  }
  const timeInput = () => screen.getByLabelText(/Post time/);

  it("shows the whole-day hint when no time is set", async () => {
    await parsed(PARSED);
    expect(timeInput()).toHaveValue("");
    expect(screen.getByText("No time: the whole day is searched (± 6 h).")).toBeInTheDocument();
  });

  it("prefills date and time from post_timestamp in the local zone", async () => {
    await parsed(withFields({ post_timestamp: Date.UTC(2025, 11, 5, 23, 30) / 1000 }));
    expect(timeInput()).toHaveValue("00:30");
    expect(screen.getByLabelText(/Post date/)).toHaveValue("06.12.2025");
  });

  it("prefills the time from post_time", async () => {
    await parsed(withFields({ post_time: "14:05" }));
    expect(timeInput()).toHaveValue("14:05");
  });

  it("shows the live window hint with zone and offset", async () => {
    await parsed(withFields({ post_time: "14:05" }));
    expect(screen.getByText("Searches from")).toBeInTheDocument();
    expect(screen.getByText("13:05 to 15:05 UTC+01:00")).toBeInTheDocument();
    expect(screen.getByText("12:05 to 14:05 UTC")).toBeInTheDocument();
  });

  it("shows the post_time_from_age warning in the list to check", async () => {
    await parsed(withFields({ warnings: ["post_time_from_age"] }));
    expect(screen.getByText(/estimated from the post age/)).toBeInTheDocument();
  });

  it("sends post_timestamp when a time is set", async () => {
    endpoints.createQueueItem.mockResolvedValue({ id: 7 });
    const user = await parsed(withFields({ post_time: "08:30" }));
    await user.click(screen.getByRole("button", { name: "Add to queue" }));
    await waitFor(() => expect(endpoints.createQueueItem).toHaveBeenCalled());
    expect(endpoints.createQueueItem.mock.calls[0]![0].post_timestamp).toBe(Date.UTC(2025, 11, 5, 7, 30) / 1000);
  });

  it("omits post_timestamp when no time is set", async () => {
    endpoints.createQueueItem.mockResolvedValue({ id: 7 });
    const user = await parsed(PARSED);
    await user.click(screen.getByRole("button", { name: "Add to queue" }));
    await waitFor(() => expect(endpoints.createQueueItem).toHaveBeenCalled());
    expect(endpoints.createQueueItem.mock.calls[0]![0]).not.toHaveProperty("post_timestamp");
  });

  it("clears the time when a new source has none", async () => {
    await parsed(withFields({ post_time: "14:05" }));
    endpoints.parseText.mockResolvedValue(PARSED);
    paste({ text: "other" });
    await waitFor(() => expect(endpoints.parseText).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(timeInput()).toHaveValue(""));
  });

  it("names the post time in a 422 post_timestamp_mismatch detail", async () => {
    endpoints.createQueueItem.mockRejectedValue(
      new ApiError(422, "validation_error", "m", {
        details: [{ loc: ["body", "post_timestamp"], type: "post_timestamp_mismatch", msg: "post timestamp does not match the post date" }],
      }),
    );
    const user = await parsed(withFields({ post_time: "08:30" }));
    await user.click(screen.getByRole("button", { name: "Add to queue" }));
    expect(await screen.findByText(/Post time: does not match the post date/)).toBeInTheDocument();
  });
});
