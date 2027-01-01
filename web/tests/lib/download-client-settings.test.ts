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

const VALUES: SabnzbdFormValues = {
  host: "sabnzbd", port: "8080", ssl: false, urlBase: "", apiKey: "", clearApiKey: false,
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
    expect(buildSabnzbdUpdate(VALUES)).toEqual({ host: "sabnzbd", port: 8080, ssl: false, url_base: "" });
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
    const values = sabnzbdFormFrom({ host: "h", port: 1, ssl: true, url_base: "/s", api_key: { configured: true } });
    expect(values).toEqual({ host: "h", port: "1", ssl: true, urlBase: "/s", apiKey: "", clearApiKey: false });
  });
});

describe("forced download by client (ADR 0022)", () => {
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
