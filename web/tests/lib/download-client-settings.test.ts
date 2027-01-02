import { describe, expect, it } from "vitest";

import {
  buildSabnzbdUpdate,
  canForceDuplicates,
  isClientKind,
  isValidUrlBase,
  sabnzbdFormFrom,
  validateSabnzbd,
  type SabnzbdFormValues,
} from "@/lib/settings/download-client";
import { canRedownload } from "@/lib/queue/status";
import { API_PROFILES, isProfileChoice, isVersionWarning, profileLabel, rangeLabel } from "@/lib/settings/client-profiles";

const VALUES: SabnzbdFormValues = {
  host: "sabnzbd", port: "8080", ssl: false, urlBase: "", apiKey: "", clearApiKey: false, apiProfile: "auto",
};

describe("active client", () => {
  it.each(["nzbget", "sabnzbd"])("accepts %s", (kind) => {
    expect(isClientKind(kind)).toBe(true);
  });

  it("refuses another client", () => {
    expect(isClientKind("qbittorrent")).toBe(false);
  });
});

describe("SABnzbd URL base (mirror of the server)", () => {
  it.each(["", "/", "/sabnzbd", "/sab/nzbd/", "/a.b_c~d-e"])("accepts %j", (value) => {
    expect(isValidUrlBase(value)).toBe(true);
  });

  it.each(["sabnzbd", "/sab nzbd", "/..", "/a/../b", "http://x", "/a?b", "//"])("refuses %j", (value) => {
    expect(isValidUrlBase(value)).toBe(false);
  });

  it("refuses a URL base longer than 100 characters", () => {
    expect(isValidUrlBase(`/${"a".repeat(100)}`)).toBe(false);
  });
});

describe("SABnzbd form validation", () => {
  it("accepts the defaults", () => {
    expect(validateSabnzbd(VALUES)).toEqual({});
  });

  it("requires the host", () => {
    expect(validateSabnzbd({ ...VALUES, host: " " }).host).toBe("required");
  });

  it("refuses an invalid host", () => {
    expect(validateSabnzbd({ ...VALUES, host: "http://sabnzbd" }).host).toBe("invalid_host");
  });

  it.each(["0", "65536", "80a", ""])("refuses the port %j", (port) => {
    expect(validateSabnzbd({ ...VALUES, port }).port).toBe("invalid_port");
  });

  it("flags an invalid URL base", () => {
    expect(validateSabnzbd({ ...VALUES, urlBase: "sabnzbd" }).urlBase).toBe("invalid_url_base");
  });

  it("refuses a new API key together with clearing it", () => {
    expect(validateSabnzbd({ ...VALUES, apiKey: "k", clearApiKey: true }).apiKey).toBe("api_key_conflict");
  });

  it("refuses control characters in the API key", () => {
    expect(validateSabnzbd({ ...VALUES, apiKey: "ab\u0007c" }).apiKey).toBe("control_chars");
  });
});

describe("SABnzbd update", () => {
  it("keeps the stored API key when the input is empty", () => {
    expect(buildSabnzbdUpdate(VALUES)).toEqual({ host: "sabnzbd", port: 8080, ssl: false, url_base: "", api_profile: "auto" });
  });

  it("replaces the API key when one is typed", () => {
    expect(buildSabnzbdUpdate({ ...VALUES, apiKey: "fictional-key" }).api_key).toBe("fictional-key");
  });

  it("clears the API key on the explicit action", () => {
    const update = buildSabnzbdUpdate({ ...VALUES, clearApiKey: true });
    expect(update.clear_api_key).toBe(true);
    expect(update).not.toHaveProperty("api_key");
  });

  it("drops the trailing slash of the URL base", () => {
    expect(buildSabnzbdUpdate({ ...VALUES, urlBase: " /sabnzbd/ " }).url_base).toBe("/sabnzbd");
  });

  it("never prefills the API key from the saved settings", () => {
    const values = sabnzbdFormFrom({ host: "h", port: 1, ssl: true, url_base: "/s", api_key: { configured: true }, api_profile: "auto" });
    expect(values).toEqual({ host: "h", port: "1", ssl: true, urlBase: "/s", apiKey: "", clearApiKey: false, apiProfile: "auto" });
  });
});

describe("forced download by client (ADR 0021)", () => {
  it("is possible in NZBGet", () => {
    expect(canForceDuplicates("nzbget")).toBe(true);
  });

  it("is never possible in SABnzbd", () => {
    expect(canForceDuplicates("sabnzbd")).toBe(false);
  });

  it("is not offered for a SABnzbd entry, whatever its final status", () => {
    expect(canRedownload({ status: "sent_to_client", download_client: "sabnzbd", download_final_status: "DELETED/COPY" })).toBe(false);
  });
});

describe("API profiles (ADR 0023)", () => {
  it("mirrors the server profiles and their tested versions", () => {
    expect(API_PROFILES.map((p) => [p.id, p.tested])).toEqual([["nzbget-26", ["26.3"]], ["sabnzbd-5", ["5.2.1"]]]);
  });

  it.each([["nzbget", "auto"], ["nzbget", "nzbget-26"], ["sabnzbd", "sabnzbd-5"]] as const)("accepts %s %s", (kind, value) => {
    expect(isProfileChoice(kind, value)).toBe(true);
  });

  it.each([["nzbget", "sabnzbd-5"], ["sabnzbd", "nzbget-26"], ["sabnzbd", "sabnzbd-99"]] as const)("refuses %s %s", (kind, value) => {
    expect(isProfileChoice(kind, value)).toBe(false);
  });

  it("warns about the same statuses as the server", () => {
    const statuses = ["tested", "untested", "unknown_major", "undetected", "forced", "forced_mismatch"] as const;
    expect(statuses.filter(isVersionWarning)).toEqual(["untested", "unknown_major", "undetected", "forced_mismatch"]);
  });

  it("labels a single major profile with its major", () => {
    expect([profileLabel("nzbget-26"), profileLabel("sabnzbd-5")]).toEqual(["NZBGet 26.x", "SABnzbd 5.x"]);
  });

  it("labels a range profile with both ends", () => {
    const range = { id: "nzbget-26", kind: "nzbget", product: "NZBGet", firstMajor: 24, lastMajor: 26, tested: [] } as const;
    expect(rangeLabel(range)).toBe("NZBGet 24.x–26.x");
  });

  it("sends the chosen profile with the SABnzbd settings", () => {
    expect(buildSabnzbdUpdate({ ...VALUES, apiProfile: "sabnzbd-5" }).api_profile).toBe("sabnzbd-5");
  });
});
