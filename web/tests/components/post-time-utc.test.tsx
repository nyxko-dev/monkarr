import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { GrabPage as RealGrabPage } from "@/components/grab/grab-page";
import { GrabStateProvider } from "@/components/grab/grab-state-provider";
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

// 2025-12-05 23:30 UTC = 2025-12-06 00:30 in Europe/Zurich (UTC+1): the day changes with the zone.
const INSTANT = Date.UTC(2025, 11, 5, 23, 30) / 1000;
const PARSED: ParseResponse = {
  ocr_text: null,
  fields: {
    subject: "SUJET-FICTIF-EXEMPLE-000", title: null, groups: ["alt.binaries.example"],
    poster: null, post_age: null, post_date: "05.12.2025", post_timestamp: INSTANT, post_time: null,
    category_label: null, category_target: "none", display_title: null,
    languages: null, source: "labels", warnings: [],
  },
};
const WINDOW = { timestamp_hours_back: 1, timestamp_hours_forward: 1, day_hours_back: 6, day_hours_forward: 6, overview_timeout: 15, overview_retries: 3 };
const settingsWith = (post_time_utc: boolean) =>
  ({ search_window: { ...WINDOW, post_time_utc } }) as unknown as PublicSettings;

function paste(text: string) {
  const event = new Event("paste", { bubbles: true, cancelable: true }) as Event & { clipboardData: unknown };
  event.clipboardData = { files: [], items: [], getData: (f: string) => (f === "text/plain" ? text : "") };
  document.body.dispatchEvent(event);
}

/** Render the page, wait for the saved settings, paste a source. */
async function parsed(fields: Partial<ParseResponse["fields"]> = {}) {
  endpoints.parseText.mockResolvedValue({ ...PARSED, fields: { ...PARSED.fields, ...fields } });
  const user = userEvent.setup();
  render(<GrabPage />);
  await act(async () => {});
  paste("x");
  await screen.findByDisplayValue("SUJET-FICTIF-EXEMPLE-000");
  return user;
}
const timeInput = () => screen.getByLabelText(/Post time/);
const dayInput = () => screen.getByLabelText(/Post date/);
const utcBox = () => screen.getByRole("checkbox", { name: "Time is in UTC" });

const ORIGINAL_TZ = process.env.TZ;
beforeEach(() => {
  Object.values(endpoints).forEach((m) => m.mockReset());
  endpoints.getSettings.mockResolvedValue(settingsWith(false));
});
afterEach(() => {
  process.env.TZ = ORIGINAL_TZ;
});

describe("Time is in UTC box (R4.13, R4.14)", () => {
  it("sits under the post time, as a labelled checkbox described by its hint", async () => {
    await parsed();
    expect(utcBox()).toHaveAccessibleDescription(/Checked: the day and time above are UTC/);
  });

  it("is unchecked by default", async () => {
    await parsed();
    expect(utcBox()).not.toBeChecked();
  });

  it("starts checked when the saved setting says UTC", async () => {
    endpoints.getSettings.mockResolvedValue(settingsWith(true));
    await parsed();
    expect(utcBox()).toBeChecked();
  });

  it("starts unchecked when the settings cannot be read", async () => {
    endpoints.getSettings.mockRejectedValue(new Error("unreadable"));
    await parsed();
    expect(utcBox()).not.toBeChecked();
  });

  it("follows the saved setting on a form typed by hand", async () => {
    endpoints.getSettings.mockResolvedValue(settingsWith(true));
    const user = userEvent.setup();
    render(<GrabPage />);
    await act(async () => {});
    await user.click(screen.getByRole("button", { name: "Type the fields by hand" }));
    expect(utcBox()).toBeChecked();
  });

  it("keeps a choice made before the settings arrive", async () => {
    let release: (value: PublicSettings) => void = () => {};
    endpoints.getSettings.mockReturnValue(new Promise<PublicSettings>((resolve) => (release = resolve)));
    const user = userEvent.setup();
    render(<GrabPage />);
    await user.click(screen.getByRole("button", { name: "Type the fields by hand" }));
    await user.click(utcBox());
    await act(async () => release(settingsWith(false)));
    expect(utcBox()).toBeChecked();
  });

  it("sends the typed day and time as UTC when checked", async () => {
    endpoints.createQueueItem.mockResolvedValue({ id: 7 });
    const user = await parsed({ post_timestamp: null });
    await user.type(timeInput(), "08:30");
    await user.click(utcBox());
    await user.click(screen.getByRole("button", { name: "Add to queue" }));
    await waitFor(() => expect(endpoints.createQueueItem).toHaveBeenCalled());
    expect(endpoints.createQueueItem.mock.calls[0]![0].post_timestamp).toBe(Date.UTC(2025, 11, 5, 8, 30) / 1000);
  });

  it("sends the typed day and time in the browser zone when unchecked", async () => {
    endpoints.createQueueItem.mockResolvedValue({ id: 7 });
    const user = await parsed({ post_timestamp: null });
    await user.type(timeInput(), "08:30");
    await user.click(screen.getByRole("button", { name: "Add to queue" }));
    await waitFor(() => expect(endpoints.createQueueItem).toHaveBeenCalled());
    expect(endpoints.createQueueItem.mock.calls[0]![0].post_timestamp).toBe(Date.UTC(2025, 11, 5, 7, 30) / 1000);
  });

  it("goes back to the saved default after a successful Add to queue", async () => {
    endpoints.createQueueItem.mockResolvedValue({ id: 7 });
    const user = await parsed({ post_timestamp: null });
    await user.click(utcBox());
    expect(utcBox()).toBeChecked();
    await user.click(screen.getByRole("button", { name: "Add to queue" }));
    await waitFor(() => expect(endpoints.createQueueItem).toHaveBeenCalled());
    await user.click(await screen.findByRole("button", { name: "Type the fields by hand" }));
    expect(utcBox()).not.toBeChecked();
  });

  it("is kept when leaving the page and coming back", async () => {
    endpoints.parseText.mockResolvedValue({ ...PARSED, fields: { ...PARSED.fields, post_timestamp: null } });
    const user = userEvent.setup();
    const Tree = ({ shown }: { shown: boolean }) => (
      <GrabStateProvider>{shown ? <RealGrabPage /> : null}</GrabStateProvider>
    );
    const { rerender } = render(<Tree shown />);
    await act(async () => {});
    paste("x");
    await screen.findByDisplayValue("SUJET-FICTIF-EXEMPLE-000");
    await user.click(utcBox());
    rerender(<Tree shown={false} />);
    rerender(<Tree shown />);
    expect(utcBox()).toBeChecked();
  });
});

describe("Time is in UTC box and a prefilled time (R4.15)", () => {
  it("writes an exact timestamp in the browser zone by default", async () => {
    await parsed();
    expect([dayInput(), timeInput()].map((i) => (i as HTMLInputElement).value)).toEqual(["06.12.2025", "00:30"]);
  });

  it("writes an exact timestamp in UTC when the setting says UTC", async () => {
    endpoints.getSettings.mockResolvedValue(settingsWith(true));
    await parsed();
    expect([dayInput(), timeInput()].map((i) => (i as HTMLInputElement).value)).toEqual(["05.12.2025", "23:30"]);
  });

  it("converts the untouched prefill when the box is toggled, keeping the instant", async () => {
    endpoints.createQueueItem.mockResolvedValue({ id: 7 });
    const user = await parsed();
    await user.click(utcBox());
    expect([dayInput(), timeInput()].map((i) => (i as HTMLInputElement).value)).toEqual(["05.12.2025", "23:30"]);
    await user.click(screen.getByRole("button", { name: "Add to queue" }));
    await waitFor(() => expect(endpoints.createQueueItem).toHaveBeenCalled());
    expect(endpoints.createQueueItem.mock.calls[0]![0].post_timestamp).toBe(INSTANT);
  });

  it("reinterprets the text without converting it once the time was edited", async () => {
    const user = await parsed();
    await user.clear(timeInput());
    await user.type(timeInput(), "01:00");
    await user.click(utcBox());
    expect([dayInput(), timeInput()].map((i) => (i as HTMLInputElement).value)).toEqual(["06.12.2025", "01:00"]);
  });

  it("reinterprets a wall-clock time from a forum label", async () => {
    const user = await parsed({ post_timestamp: null, post_time: "14:05" });
    await user.click(utcBox());
    expect(timeInput()).toHaveValue("14:05");
    expect(dayInput()).toHaveValue("05.12.2025");
  });
});

describe("window hint with both zones (R4.16)", () => {
  it("shows the browser zone line and the UTC line, under a first line", async () => {
    await parsed({ post_timestamp: null, post_time: "06:17" });
    expect(screen.getByText("Searches from")).toBeInTheDocument();
    expect(screen.getByText("05:17 to 07:17 UTC+01:00")).toBeInTheDocument();
    expect(screen.getByText("04:17 to 06:17 UTC")).toBeInTheDocument();
  });

  it("shows both lines too when the box is checked, for the UTC reading", async () => {
    endpoints.getSettings.mockResolvedValue(settingsWith(true));
    await parsed({ post_timestamp: null, post_time: "06:17" });
    expect(screen.getByText("06:17 to 08:17 UTC+01:00")).toBeInTheDocument();
    expect(screen.getByText("05:17 to 07:17 UTC")).toBeInTheDocument();
  });

  it("shows the lines as separate elements", async () => {
    await parsed({ post_timestamp: null, post_time: "06:17" });
    const lines = ["Searches from", "05:17 to 07:17 UTC+01:00", "04:17 to 06:17 UTC"].map((t) => screen.getByText(t));
    expect(new Set(lines.map((l) => l.parentElement)).size).toBe(1);
    expect(new Set(lines).size).toBe(3);
  });

  it("shows only the UTC line when the browser is UTC", async () => {
    process.env.TZ = "UTC";
    await parsed({ post_timestamp: null, post_time: "06:17" });
    expect(screen.getByText("05:17 to 07:17 UTC")).toBeInTheDocument();
    expect(screen.queryByText(/UTC\+00:00/)).toBeNull();
    expect(screen.getAllByText(/^05:17 to 07:17/)).toHaveLength(1);
  });
});
