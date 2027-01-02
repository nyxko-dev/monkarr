import { describe, expect, it } from "vitest";

import {
  buildCategoriesUpdate,
  buildNzbgetUpdate,
  buildUsenetUpdate,
  categoriesFormFrom,
  isValidHost,
  nzbgetFormFrom,
  secretDisplay,
  usenetFormFrom,
  validateCategories,
  validateProvider,
  type ProviderFormValues,
} from "@/lib/settings/form";

const base: ProviderFormValues = {
  host: "news.example.invalid", port: "563", ssl: true, username: "user", password: "", clearPassword: false, connections: "4", apiProfile: "auto",
};

describe("secret semantics (R7.4)", () => {
  it("keeps the stored secret when the input is empty (no password key)", () => {
    const update = buildUsenetUpdate(base);
    expect("password" in update).toBe(false);
    expect("clear_password" in update).toBe(false);
  });

  it("replaces the secret when a value is typed", () => {
    expect(buildUsenetUpdate({ ...base, password: "new" }).password).toBe("new");
  });

  it("clears the secret on the explicit action", () => {
    const update = buildNzbgetUpdate({ ...base, clearPassword: true });
    expect(update.clear_password).toBe(true);
    expect("password" in update).toBe(false);
  });

  it("refuses typing a value while clearing", () => {
    expect(validateProvider({ ...base, password: "x", clearPassword: true }, { hostRequired: false, withConnections: true }).password).toBe("password_conflict");
  });

  it("shows the configured state for an untouched stored secret", () => {
    expect(secretDisplay(true, { password: "", clearPassword: false })).toBe("configured");
    expect(secretDisplay(false, { password: "", clearPassword: false })).toBe("empty");
    expect(secretDisplay(true, { password: "x", clearPassword: false })).toBe("will_replace");
    expect(secretDisplay(true, { password: "", clearPassword: true })).toBe("will_clear");
  });

  it("never prefills the secret from the public view", () => {
    const form = usenetFormFrom({ host: "h", port: 563, ssl: true, username: "u", password: { configured: true }, connections: 4 });
    expect(form.password).toBe("");
  });
});

describe("provider validation (R8.1)", () => {
  const opts = { hostRequired: true, withConnections: true };
  it("accepts hostnames and IPs, refuses schemes, ports and spaces", () => {
    expect(isValidHost("nzbget")).toBe(true);
    expect(isValidHost("news.example.invalid")).toBe(true);
    expect(isValidHost("192.168.1.10")).toBe(true);
    expect(isValidHost("::1")).toBe(true);
    expect(isValidHost("https://x")).toBe(false);
    expect(isValidHost("host:6789")).toBe(false);
    expect(isValidHost("a b")).toBe(false);
    expect(isValidHost("999.1.1.1")).toBe(false);
  });
  it("bounds the port to 1..65535", () => {
    expect(validateProvider({ ...base, port: "0" }, opts).port).toBe("invalid_port");
    expect(validateProvider({ ...base, port: "65536" }, opts).port).toBe("invalid_port");
    expect(validateProvider({ ...base, port: "65535" }, opts).port).toBeUndefined();
  });
  it("bounds connections to 1..100", () => {
    expect(validateProvider({ ...base, connections: "101" }, opts).connections).toBe("invalid_connections");
    expect(validateProvider({ ...base, connections: "0" }, opts).connections).toBe("invalid_connections");
  });
  it("sends an empty optional host as null", () => {
    expect(buildUsenetUpdate({ ...base, host: " " }).host).toBeNull();
  });
});

describe("categories", () => {
  const form = categoriesFormFrom({
    sonarr_category: "tv", radarr_category: "movies",
    rules: [{ pattern: "*Séries*", target: "sonarr", client_category: null }],
  });
  it("round-trips the rules", () => {
    expect(buildCategoriesUpdate(form).rules).toEqual([{ pattern: "*Séries*", target: "sonarr", client_category: null }]);
  });
  it("refuses a pattern made only of wildcards (R5)", () => {
    const bad = { ...form, rules: [{ ...form.rules[0]!, pattern: "**" }] };
    expect(validateCategories(bad).rule[form.rules[0]!.key]?.pattern).toBe("pattern_empty");
  });
  it("refuses category names with edge spaces", () => {
    expect(validateCategories({ ...form, sonarr: " tv" }).sonarr).toBe("edge_spaces");
  });
});

describe("NZBGet API profile (ADR 0023)", () => {
  it("shows the saved profile and sends it back", () => {
    const values = nzbgetFormFrom({ host: "nzbget", port: 6789, ssl: false, username: "u", password: { configured: true }, api_profile: "nzbget-26" });
    expect(values.apiProfile).toBe("nzbget-26");
    expect(buildNzbgetUpdate(values).api_profile).toBe("nzbget-26");
  });
});
