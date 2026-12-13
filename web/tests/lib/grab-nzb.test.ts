import { describe, expect, it } from "vitest";

import type { NzbInspection } from "@/lib/api/types";
import {
  buildNzbRequest,
  isNzbFile,
  MAX_NZB_BYTES,
  nzbFormFrom,
  readNzbFile,
  toBase64,
  validateNzbForm,
} from "@/lib/grab/nzb";

const INSPECTION: NzbInspection = {
  filename: "Serie.Fictive.S01E02.nzb",
  release: "Serie.Fictive.S01E02",
  reference_password: "mdp-fictif",
  category_label: "Séries",
  category_target: "sonarr",
  target_source: "meta",
  nzbget_category: "tv",
  summary: { file_count: 2, total_bytes: 751000, segment_count: 3, groups: ["alt.binaries.example"], posters: [], posted_at: null, has_par2: true },
  warnings: ["nzb_password_from_meta"],
  duplicate: null,
};

describe("NZB file recognition", () => {
  it("recognizes an NZB by its extension, whatever the case", () => {
    expect(isNzbFile({ name: "Film.Fictif.NZB", type: "" })).toBe(true);
  });

  it("recognizes an NZB by its media type", () => {
    expect(isNzbFile({ name: "fichier", type: "application/x-nzb" })).toBe(true);
  });

  it("does not take an image for an NZB", () => {
    expect(isNzbFile({ name: "capture.png", type: "image/png" })).toBe(false);
  });
});

describe("NZB file reading", () => {
  it("encodes the bytes in base64", () => {
    expect(toBase64(new TextEncoder().encode("<nzb/>"))).toBe(btoa("<nzb/>"));
  });

  it("encodes a file larger than one chunk", () => {
    const bytes = new Uint8Array(0x8000 * 2 + 5).fill(65);
    expect(atob(toBase64(bytes))).toHaveLength(bytes.length);
  });

  it("reads a file as base64", async () => {
    const file = new File(["<nzb/>"], "f.nzb");
    expect(await readNzbFile(file)).toEqual({ base64: btoa("<nzb/>") });
  });

  it("refuses an empty file", async () => {
    expect(await readNzbFile(new File([], "f.nzb"))).toEqual({ issue: "empty" });
  });

  it("refuses a file over 16 MiB without reading it", async () => {
    const file = new File(["x"], "f.nzb");
    Object.defineProperty(file, "size", { value: MAX_NZB_BYTES + 1 });
    expect(await readNzbFile(file)).toEqual({ issue: "too_large" });
  });
});

describe("NZB form", () => {
  it("is prefilled from the inspection", () => {
    expect(nzbFormFrom(INSPECTION)).toEqual({
      title: "Serie.Fictive.S01E02",
      referencePassword: "mdp-fictif",
      categoryTarget: "sonarr",
      categoryLabel: "Séries",
    });
  });

  it("needs a release name", () => {
    expect(validateNzbForm({ ...nzbFormFrom(INSPECTION), title: "  " })).toEqual({ title: "required" });
  });

  it("refuses a password with a control character", () => {
    expect(validateNzbForm({ ...nzbFormFrom(INSPECTION), referencePassword: "a\u0007b" })).toEqual({
      referencePassword: "control_chars",
    });
  });

  it("builds the queue request with the NZB, the trimmed release and the password", () => {
    const body = buildNzbRequest({ ...nzbFormFrom(INSPECTION), title: " R " }, { base64: "QUJD", filename: "f.nzb" }, true);
    expect(body).toEqual({
      nzb: "QUJD",
      filename: "f.nzb",
      title: "R",
      reference_password: "mdp-fictif",
      category_target: "sonarr",
      category_label: "Séries",
      priority: true,
    });
  });

  it("omits an empty password and an empty category label", () => {
    const body = buildNzbRequest(
      { ...nzbFormFrom(INSPECTION), referencePassword: "", categoryLabel: "" },
      { base64: "QUJD", filename: null },
      false,
    );
    expect(body).not.toHaveProperty("reference_password");
    expect(body.category_label).toBeNull();
  });
});
