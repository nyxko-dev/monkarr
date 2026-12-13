import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { GrabPage } from "@/tests/support/harness";
import type { ParseResponse } from "@/lib/api/types";

const endpoints = vi.hoisted(() => ({ parseText: vi.fn(), parseImage: vi.fn(), createQueueItem: vi.fn() }));
vi.mock("@/lib/api/endpoints", () => endpoints);
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), replace: vi.fn() }), usePathname: () => "/grab" }));

const LINK = "nzblnk:?t=Release.Fictive&h=SUJET-FICTIF-777&g=a.b.fictif&p=pw-fictif-42";
const RESPONSE: ParseResponse = {
  ocr_text: null,
  reference_password: "pw-fictif-42",
  fields: {
    subject: "SUJET-FICTIF-777", title: "Release.Fictive", groups: ["alt.binaries.fictif"],
    poster: null, post_age: null, post_date: "10.01.2026", post_timestamp: null, post_time: null,
    category_label: null, category_target: null, display_title: null, languages: null,
    source: "nzblnk", warnings: ["password_from_nzblnk"],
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
}

const passwordInput = () => document.getElementById("reference-password") as HTMLInputElement;

beforeEach(() => Object.values(endpoints).forEach((m) => m.mockReset()));

describe("NZBLNK password (ADR 0017)", () => {
  it("fills the reference password from a pasted NZBLNK link", async () => {
    endpoints.parseText.mockResolvedValue(RESPONSE);
    render(<GrabPage />);
    paste({ text: LINK });
    await waitFor(() => expect(passwordInput()).toHaveValue("pw-fictif-42"));
  });

  it("asks to proofread the password filled in from the link", async () => {
    endpoints.parseText.mockResolvedValue(RESPONSE);
    render(<GrabPage />);
    paste({ text: LINK });
    expect(await screen.findByText(/filled in from the NZBLNK link: proofread it/)).toBeInTheDocument();
  });

  it("fills the password from a screenshot whose text holds a link password", async () => {
    endpoints.parseImage.mockResolvedValue({ ...RESPONSE, ocr_text: LINK });
    URL.createObjectURL = vi.fn(() => "blob:fake");
    render(<GrabPage />);
    paste({ files: [new File([new Uint8Array([1])], "capture.png", { type: "image/png" })] });
    await screen.findByDisplayValue("SUJET-FICTIF-777");
    expect(passwordInput()).toHaveValue("pw-fictif-42");
  });

  it("warns that the text recognition may misread a link password read from a screenshot", async () => {
    endpoints.parseImage.mockResolvedValue({ ...RESPONSE, ocr_text: LINK });
    URL.createObjectURL = vi.fn(() => "blob:fake");
    render(<GrabPage />);
    paste({ files: [new File([new Uint8Array([1])], "capture.png", { type: "image/png" })] });
    expect(await screen.findByText(/read from the NZBLNK link of the screenshot/)).toBeInTheDocument();
  });

  it("clears an earlier password when the new text has no link password", async () => {
    endpoints.parseText.mockResolvedValueOnce(RESPONSE);
    endpoints.parseText.mockResolvedValueOnce({ ...RESPONSE, reference_password: null, fields: { ...RESPONSE.fields, warnings: [] } });
    render(<GrabPage />);
    paste({ text: LINK });
    await waitFor(() => expect(passwordInput()).toHaveValue("pw-fictif-42"));
    paste({ text: "nzblnk:?t=Autre&h=AUTRE-FICTIF" });
    await waitFor(() => expect(passwordInput()).toHaveValue(""));
  });

  it("mentions NZBLNK links in the paste zone", () => {
    render(<GrabPage />);
    expect(screen.getByText("Paste a screenshot, the forum text or an NZBLNK link here")).toBeInTheDocument();
  });
});
