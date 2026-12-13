import { describe, expect, it } from "vitest";

import { buildQueueUpdate, parseHistoryDays, queueFormFrom, validateQueueSettings } from "@/lib/settings/queue";

describe("queue settings form", () => {
  it.each(["1", "30", "365", " 30 "])("accepts %j days", (historyDays) => {
    expect(validateQueueSettings({ historyDays })).toEqual({});
  });

  it.each(["0", "366", "-1", "abc", "", "1.5", "10000"])("rejects %j days", (historyDays) => {
    expect(validateQueueSettings({ historyDays }).historyDays).toBe("invalid_history_days");
  });

  it("reads the saved value as text", () => {
    expect(queueFormFrom({ history_days: 30 })).toEqual({ historyDays: "30" });
  });

  it("parses a number of days or returns null", () => {
    expect(parseHistoryDays("45")).toBe(45);
    expect(parseHistoryDays("0")).toBeNull();
  });

  it("sends only a changed value", () => {
    expect(buildQueueUpdate({ historyDays: "60" }, { history_days: 30 })).toEqual({ history_days: 60 });
    expect(buildQueueUpdate({ historyDays: "30" }, { history_days: 30 })).toEqual({});
  });
});
