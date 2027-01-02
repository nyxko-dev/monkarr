import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { GrabPage } from "@/tests/support/harness";
import type { ParseResponse, PublicSettings } from "@/lib/api/types";

const endpoints = vi.hoisted(() => ({
  parseText: vi.fn(),
  parseImage: vi.fn(),
  createQueueItem: vi.fn(),
  getSettings: vi.fn(),
}));
vi.mock("@/lib/api/endpoints", () => endpoints);
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), usePathname: () => "/grab" }));

const PARSED: ParseResponse = {
  ocr_text: null,
  fields: {
    subject: "SUJET-FICTIF-EXEMPLE-000", title: null, groups: ["alt.binaries.example"],
    poster: null, post_age: null, post_date: "05.12.2025", post_timestamp: null, post_time: null,
    category_label: null, category_target: "none", display_title: null,
    languages: null, source: "labels", warnings: [],
  },
};
const settingsWith = (search_window: PublicSettings["search_window"]) =>
  ({ search_window }) as unknown as PublicSettings;

function paste(text: string) {
  const event = new Event("paste", { bubbles: true, cancelable: true }) as Event & { clipboardData: unknown };
  event.clipboardData = { files: [], items: [], getData: (f: string) => (f === "text/plain" ? text : "") };
  document.body.dispatchEvent(event);
}

async function parsed(post_time: string | null = null) {
  endpoints.parseText.mockResolvedValue({ ...PARSED, fields: { ...PARSED.fields, post_time } });
  const user = userEvent.setup();
  render(<GrabPage />);
  paste("x");
  await screen.findByDisplayValue("SUJET-FICTIF-EXEMPLE-000");
  return user;
}
const timeInput = () => screen.getByLabelText(/Post time/);

beforeEach(() => {
  Object.values(endpoints).forEach((m) => m.mockReset());
  endpoints.getSettings.mockRejectedValue(new Error("unreadable"));
});

describe("post time field (24 h text input)", () => {
  it("is a text input, not a native time input", async () => {
    await parsed();
    expect(timeInput()).toHaveAttribute("type", "text");
    expect(timeInput()).not.toHaveAttribute("type", "time");
  });

  it("has an HH:MM placeholder, numeric keyboard and 5 characters max", async () => {
    await parsed();
    expect(timeInput()).toHaveAttribute("placeholder", "HH:MM");
    expect(timeInput()).toHaveAttribute("inputmode", "numeric");
    expect(timeInput()).toHaveAttribute("maxlength", "5");
  });

  it("normalizes 9:05 to 09:05 on blur", async () => {
    const user = await parsed();
    await user.type(timeInput(), "9:05");
    await user.tab();
    expect(timeInput()).toHaveValue("09:05");
  });

  it("accepts 23:45 and sends it as a timestamp", async () => {
    endpoints.createQueueItem.mockResolvedValue({ id: 7 });
    const user = await parsed();
    await user.type(timeInput(), "23:45");
    await user.click(screen.getByLabelText(/Reference password/, { selector: "input" }));
    await user.click(screen.getByRole("button", { name: "Add to queue" }));
    await waitFor(() => expect(endpoints.createQueueItem).toHaveBeenCalled());
    expect(endpoints.createQueueItem.mock.calls[0]![0].post_timestamp).toBe(Date.UTC(2025, 11, 5, 22, 45) / 1000);
  });

  it.each(["24:00", "12:60", "7pm"])("refuses %s with the field error", async (bad) => {
    const user = await parsed();
    await user.type(timeInput(), bad);
    await user.tab();
    expect(await screen.findByText(/Invalid time: use HH:MM, 24-hour clock/)).toBeInTheDocument();
    expect(timeInput()).toHaveAttribute("aria-invalid", "true");
  });

  it("keeps an invalid time as typed on blur and blocks Launch", async () => {
    const user = await parsed();
    await user.type(timeInput(), "24:00");
    await user.tab();
    expect(timeInput()).toHaveValue("24:00");
    expect(screen.getByRole("button", { name: "Add to queue" })).toBeDisabled();
  });

  it("prefills a 24 h HH:MM time", async () => {
    await parsed("18:05");
    expect(timeInput()).toHaveValue("18:05");
  });
});

describe("post time hint with the saved search window", () => {
  it("uses the saved symmetric timestamp margins", async () => {
    endpoints.getSettings.mockResolvedValue(
      settingsWith({ timestamp_hours_back: 2, timestamp_hours_forward: 2, day_hours_back: 6, day_hours_forward: 6, overview_timeout: 15, overview_retries: 3, post_time_utc: false }),
    );
    await parsed("14:05");
    expect(await screen.findByText("12:05 to 16:05 UTC+01:00")).toBeInTheDocument();
    expect(screen.getByText("11:05 to 15:05 UTC")).toBeInTheDocument();
  });

  it("uses asymmetric timestamp margins", async () => {
    endpoints.getSettings.mockResolvedValue(
      settingsWith({ timestamp_hours_back: 3, timestamp_hours_forward: 1, day_hours_back: 6, day_hours_forward: 6, overview_timeout: 15, overview_retries: 3, post_time_utc: false }),
    );
    await parsed("14:05");
    expect(await screen.findByText("11:05 to 15:05 UTC+01:00")).toBeInTheDocument();
    expect(screen.getByText("10:05 to 14:05 UTC")).toBeInTheDocument();
  });

  it("shows the range without wall-clock bounds when it spans a day or more", async () => {
    endpoints.getSettings.mockResolvedValue(
      settingsWith({ timestamp_hours_back: 24, timestamp_hours_forward: 24, day_hours_back: 6, day_hours_forward: 6, overview_timeout: 15, overview_retries: 3, post_time_utc: false }),
    );
    await parsed("14:05");
    expect(await screen.findByText("Searches time ± 24 h (Europe/Zurich, UTC+01:00).")).toBeInTheDocument();
  });

  it("uses the saved day margins when no time is set", async () => {
    endpoints.getSettings.mockResolvedValue(
      settingsWith({ timestamp_hours_back: 1, timestamp_hours_forward: 1, day_hours_back: 12, day_hours_forward: 1, overview_timeout: 15, overview_retries: 3, post_time_utc: false }),
    );
    await parsed();
    expect(await screen.findByText("No time: the whole day is searched (− 12 h to + 1 h).")).toBeInTheDocument();
  });

  it("falls back to the defaults when the settings cannot be read", async () => {
    await parsed();
    expect(screen.getByText("No time: the whole day is searched (± 6 h).")).toBeInTheDocument();
  });
});
