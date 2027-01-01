import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { GrabPage } from "@/tests/support/harness";
import { ApiError } from "@/lib/api/client";
import type { NzbInspection, ParseResponse } from "@/lib/api/types";

const endpoints = vi.hoisted(() => ({
  parseText: vi.fn(),
  parseImage: vi.fn(),
  createQueueItem: vi.fn(),
  inspectNzb: vi.fn(),
  createNzbQueueItem: vi.fn(),
}));
vi.mock("@/lib/api/endpoints", () => endpoints);

const router = vi.hoisted(() => ({ push: vi.fn(), replace: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => router, usePathname: () => "/grab" }));

const PARSED: ParseResponse = {
  ocr_text: null,
  reference_password: null,
  fields: {
    subject: "SUJET-FICTIF-000", title: null, groups: ["alt.binaries.example"], poster: null, post_age: null,
    post_date: null, post_timestamp: null, post_time: null, category_label: "Divers", category_target: null,
    display_title: null, languages: null, source: "labels", warnings: ["category_unresolved"],
  },
};

const INSPECTION: NzbInspection = {
  filename: "Serie.Fictive.S01E02.nzb",
  release: "Serie.Fictive.S01E02",
  reference_password: "mdp-fictif",
  category_label: null,
  category_target: "sonarr",
  target_source: "guess",
  nzbget_category: "tv",
  summary: {
    file_count: 2, total_bytes: 751000, segment_count: 3, groups: ["alt.binaries.example"],
    posters: ["poster@example.invalid"], posted_at: "2026-01-09T20:20:00Z", has_par2: true,
  },
  warnings: ["nzb_password_from_meta", "nzb_category_guessed"],
  duplicate: null,
};

const toggle = (name: RegExp) => screen.getByRole("button", { name });
const sourceStep = () => toggle(/^Source/);
const detailsStep = () => toggle(/^(Post details|NZB file details)/);
const zone = () => screen.getByRole("group", { name: "Paste zone" });
const nzbFile = (name = "Serie.Fictive.S01E02.nzb") => new File(["<nzb/>"], name, { type: "" });

async function pasteText(user: ReturnType<typeof userEvent.setup>) {
  endpoints.parseText.mockResolvedValue(PARSED);
  await user.type(screen.getByLabelText(/Or paste/), "Release : X");
  await user.click(screen.getByRole("button", { name: "Parse text" }));
  await screen.findByDisplayValue("SUJET-FICTIF-000");
}

async function dropNzb(file = nzbFile()) {
  fireEvent.drop(zone(), { dataTransfer: { files: [file] } });
  await screen.findByDisplayValue("Serie.Fictive.S01E02");
}

beforeEach(() => {
  Object.values(endpoints).forEach((m) => m.mockReset());
  router.push.mockReset();
  endpoints.inspectNzb.mockResolvedValue(INSPECTION);
});

describe("stepper of the two steps", () => {
  it("shows the source first, the details ahead", () => {
    render(<GrabPage />);
    expect(sourceStep()).toHaveAttribute("aria-current", "step");
    expect(detailsStep()).not.toHaveAttribute("aria-current");
  });

  it("cannot show the details before a source or a manual entry", async () => {
    const user = userEvent.setup();
    render(<GrabPage />);
    expect(detailsStep()).toHaveAttribute("aria-disabled", "true");
    expect(detailsStep()).toHaveTextContent("Provide a source in step 1");
    await user.click(detailsStep());
    expect(detailsStep()).not.toHaveAttribute("aria-current");
  });

  it("moves to the details once a text is read, the source summarized", async () => {
    const user = userEvent.setup();
    render(<GrabPage />);
    await pasteText(user);
    expect(sourceStep()).not.toHaveAttribute("aria-current");
    expect(sourceStep()).toHaveTextContent("Forum text · detected fields: 2");
    expect(detailsStep()).toHaveAttribute("aria-current", "step");
  });

  it("goes back to the source on a click, the details summarized", async () => {
    const user = userEvent.setup();
    render(<GrabPage />);
    await pasteText(user);
    await user.click(sourceStep());
    expect(sourceStep()).toHaveAttribute("aria-current", "step");
    expect(detailsStep()).not.toHaveAttribute("aria-current");
    expect(detailsStep()).toHaveTextContent("SUJET-FICTIF-000");
  });

  it("marks the source done with a check once the details are shown", async () => {
    const user = userEvent.setup();
    render(<GrabPage />);
    await pasteText(user);
    expect(sourceStep()).toHaveAttribute("data-step-state", "done");
    expect(within(sourceStep()).getByText("(done)")).toBeInTheDocument();
    expect(within(sourceStep()).getByTestId("step-badge")).not.toHaveTextContent("1");
  });

  it("shows only the panel of the current step", async () => {
    const user = userEvent.setup();
    render(<GrabPage />);
    await pasteText(user);
    expect(screen.queryByRole("region", { name: "Source" })).toBeNull();
    expect(screen.getByRole("region", { name: "Post details" })).toBeInTheDocument();
  });

  it("goes back to the details without losing what was typed", async () => {
    const user = userEvent.setup();
    render(<GrabPage />);
    await pasteText(user);
    await user.type(screen.getByLabelText(/Post date/), "01.01.2026");
    await user.click(sourceStep());
    await user.click(detailsStep());
    expect(screen.getByLabelText(/Post date/)).toHaveValue("01.01.2026");
  });

  it("shows empty search fields when the fields are typed by hand", async () => {
    const user = userEvent.setup();
    render(<GrabPage />);
    await user.click(screen.getByRole("button", { name: "Type the fields by hand" }));
    expect(detailsStep()).toHaveAttribute("aria-current", "step");
    expect(screen.getByLabelText(/Subject to search/)).toHaveValue("");
    expect(sourceStep()).toHaveTextContent("Fields typed by hand");
  });
});

describe("dynamic search fields", () => {
  it("lists the blocks to fix or check first", async () => {
    const user = userEvent.setup();
    const { container } = render(<GrabPage />);
    await pasteText(user);
    const blocks = Array.from(container.querySelectorAll("[data-block]")).map((el) => el.getAttribute("data-block"));
    expect(blocks).toEqual(["when", "category", "subject", "groups", "title", "password"]);
    expect(screen.getByRole("heading", { name: "To fix or check" })).toBeInTheDocument();
  });

  it("marks a missing value to fix and a warned value to check", async () => {
    const user = userEvent.setup();
    const { container } = render(<GrabPage />);
    await pasteText(user);
    expect(container.querySelector('[data-block="when"]')).toHaveAttribute("data-state", "fix");
    expect(container.querySelector('[data-block="category"]')).toHaveAttribute("data-state", "check");
  });

  it("marks the values read from the source as detected", async () => {
    const user = userEvent.setup();
    const { container } = render(<GrabPage />);
    await pasteText(user);
    const subject = container.querySelector('[data-block="subject"]') as HTMLElement;
    expect(subject).toHaveAttribute("data-state", "detected");
    expect(within(subject).getByText("Detected")).toBeInTheDocument();
  });

  it("keeps a fixed block in place and drops its mark", async () => {
    const user = userEvent.setup();
    const { container } = render(<GrabPage />);
    await pasteText(user);
    await user.type(screen.getByLabelText(/Post date/), "01.01.2026");
    const blocks = Array.from(container.querySelectorAll("[data-block]")).map((el) => el.getAttribute("data-block"));
    expect(blocks[0]).toBe("when");
    expect(container.querySelector('[data-block="when"]')).toHaveAttribute("data-state", "none");
  });

  it("shows no marks for fields typed by hand", async () => {
    const user = userEvent.setup();
    const { container } = render(<GrabPage />);
    await user.click(screen.getByRole("button", { name: "Type the fields by hand" }));
    expect(screen.queryAllByTestId("block-mark")).toHaveLength(0);
    expect(container.querySelector('[data-block]')).toHaveAttribute("data-block", "subject");
  });
});

describe("undetermined category", () => {
  const notice = () => screen.queryByTestId("category-notice");

  it("asks to choose the destination when the source gave none", async () => {
    const user = userEvent.setup();
    render(<GrabPage />);
    await pasteText(user);
    expect(notice()).toHaveTextContent("Category not determined.");
    expect(screen.getByLabelText("Download category")).toHaveAccessibleDescription(/Category not determined/);
  });

  it("drops the notice once a destination is chosen", async () => {
    const user = userEvent.setup();
    render(<GrabPage />);
    await pasteText(user);
    await user.selectOptions(screen.getByLabelText("Download category"), "sonarr");
    expect(notice()).toBeNull();
  });

  it("shows no notice when the source gave the category", async () => {
    endpoints.parseText.mockResolvedValue({
      ...PARSED,
      fields: { ...PARSED.fields, category_target: "sonarr", warnings: [] },
    });
    const user = userEvent.setup();
    render(<GrabPage />);
    await user.type(screen.getByLabelText(/Or paste/), "Release : X");
    await user.click(screen.getByRole("button", { name: "Parse text" }));
    await screen.findByDisplayValue("SUJET-FICTIF-000");
    expect(notice()).toBeNull();
  });

  it("shows no notice for fields typed by hand", async () => {
    const user = userEvent.setup();
    render(<GrabPage />);
    await user.click(screen.getByRole("button", { name: "Type the fields by hand" }));
    expect(notice()).toBeNull();
  });

  it("asks to choose the destination of an NZB that tells none", async () => {
    endpoints.inspectNzb.mockResolvedValue({
      ...INSPECTION, category_target: "none", target_source: "none", warnings: [],
    });
    const { container } = render(<GrabPage />);
    await dropNzb();
    expect(notice()).toBeInTheDocument();
    expect(container.querySelector('[data-block="category"]')).toHaveAttribute("data-state", "check");
  });

  it("shows no notice for a guessed NZB destination", async () => {
    render(<GrabPage />);
    await dropNzb();
    expect(notice()).toBeNull();
  });
});

describe("NZB file (ADR 0018)", () => {
  it("reads a dropped NZB file and sends it to the inspection in base64", async () => {
    render(<GrabPage />);
    await dropNzb();
    expect(endpoints.inspectNzb).toHaveBeenCalledWith(btoa("<nzb/>"), "Serie.Fictive.S01E02.nzb");
  });

  it("accepts an NZB file from the file picker", async () => {
    const user = userEvent.setup({ applyAccept: false });
    const { container } = render(<GrabPage />);
    await user.upload(container.querySelector("#source-file") as HTMLInputElement, nzbFile());
    expect(await screen.findByDisplayValue("Serie.Fictive.S01E02")).toBeInTheDocument();
  });

  it("shows only the fields an NZB needs, prefilled", async () => {
    render(<GrabPage />);
    await dropNzb();
    expect(detailsStep()).toHaveTextContent("NZB file details");
    expect(screen.queryByLabelText(/Subject to search/)).toBeNull();
    expect(screen.queryByLabelText(/Post date/)).toBeNull();
    expect(screen.getByLabelText(/Reference password/, { selector: "input" })).toHaveValue("mdp-fictif");
    expect(screen.getByLabelText("Download category")).toHaveValue("sonarr");
  });

  it("asks to check a guessed destination and a password read from the file", async () => {
    const { container } = render(<GrabPage />);
    await dropNzb();
    expect(container.querySelector('[data-block="category"]')).toHaveAttribute("data-state", "check");
    expect(container.querySelector('[data-block="password"]')).toHaveAttribute("data-state", "check");
    expect(screen.getByText(/guessed from the release name/, { selector: "li" })).toBeInTheDocument();
  });

  it("summarizes the file in the side panel", async () => {
    render(<GrabPage />);
    await dropNzb();
    const panel = screen.getByRole("complementary", { name: "NZB file" });
    expect(within(panel).getByText("Serie.Fictive.S01E02.nzb")).toBeInTheDocument();
    expect(within(panel).getByText("poster@example.invalid")).toBeInTheDocument();
  });

  it("closes the source into the file name", async () => {
    render(<GrabPage />);
    await dropNzb();
    expect(sourceStep()).toHaveTextContent("NZB file · Serie.Fictive.S01E02.nzb");
  });

  it("flags a duplicate with a link to the entry", async () => {
    endpoints.inspectNzb.mockResolvedValue({
      ...INSPECTION,
      warnings: [...INSPECTION.warnings, "nzb_duplicate"],
      duplicate: { item_id: 9, status: "sent_to_nzbget", triggered_at: null, visible: true },
    });
    render(<GrabPage />);
    await dropNzb();
    expect(screen.getByRole("link", { name: "See that entry" })).toHaveAttribute("href", "/queue?item=9");
  });

  it("adds the NZB to the queue with the checked fields and opens the entry", async () => {
    endpoints.createNzbQueueItem.mockResolvedValue({ id: 12 });
    const user = userEvent.setup();
    render(<GrabPage />);
    await dropNzb();
    await user.selectOptions(screen.getByLabelText("Download category"), "radarr");
    await user.click(screen.getByRole("button", { name: "Add to queue" }));
    await waitFor(() => expect(router.push).toHaveBeenCalledWith("/queue?item=12"));
    expect(endpoints.createNzbQueueItem).toHaveBeenCalledWith({
      nzb: btoa("<nzb/>"),
      filename: "Serie.Fictive.S01E02.nzb",
      title: "Serie.Fictive.S01E02",
      reference_password: "mdp-fictif",
      category_target: "radarr",
      category_label: null,
      priority: false,
    });
    expect(endpoints.createQueueItem).not.toHaveBeenCalled();
  });

  it("is cleared once added, back to step 1", async () => {
    endpoints.createNzbQueueItem.mockResolvedValue({ id: 12 });
    const user = userEvent.setup();
    render(<GrabPage />);
    await dropNzb();
    await user.click(screen.getByRole("button", { name: "Add to queue" }));
    await waitFor(() => expect(router.push).toHaveBeenCalled());
    expect(sourceStep()).toHaveAttribute("aria-current", "step");
    expect(screen.queryByDisplayValue("mdp-fictif")).toBeNull();
    expect(screen.queryByRole("complementary", { name: "NZB file" })).toBeNull();
  });

  it("keeps Add to queue disabled without a release name", async () => {
    const user = userEvent.setup();
    render(<GrabPage />);
    await dropNzb();
    await user.clear(screen.getByLabelText(/Release name/));
    expect(screen.getByRole("button", { name: "Add to queue" })).toBeDisabled();
  });

  it("shows the reason of a refused NZB and stays on step 1", async () => {
    endpoints.inspectNzb.mockRejectedValue(new ApiError(422, "nzb_invalid", "x"));
    render(<GrabPage />);
    fireEvent.drop(zone(), { dataTransfer: { files: [nzbFile()] } });
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(sourceStep()).toHaveAttribute("aria-current", "step");
  });

  it("refuses a dropped file that is neither an image nor an NZB", async () => {
    render(<GrabPage />);
    fireEvent.drop(zone(), { dataTransfer: { files: [new File(["x"], "notes.txt", { type: "text/plain" })] } });
    expect(await screen.findByText(/neither an image .* nor an NZB file/)).toBeInTheDocument();
    expect(endpoints.inspectNzb).not.toHaveBeenCalled();
  });

  it("refuses an empty NZB file without calling the server", async () => {
    render(<GrabPage />);
    fireEvent.drop(zone(), { dataTransfer: { files: [new File([], "vide.nzb")] } });
    expect(await screen.findByText("This NZB file is empty.")).toBeInTheDocument();
    expect(endpoints.inspectNzb).not.toHaveBeenCalled();
  });
});
