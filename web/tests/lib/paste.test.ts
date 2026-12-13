import { describe, expect, it, vi } from "vitest";

import { classifyClipboard, isEditableTarget, type ClipboardLike } from "@/lib/grab/paste";

const image = new File([new Uint8Array([1, 2, 3])], "shot.png", { type: "image/png" });

function clip(text: string, files: File[] = []): ClipboardLike {
  return { files, getData: (f) => (f === "text/plain" ? text : "") };
}

describe("clipboard routing", () => {
  it("routes text to the text parser", () => {
    expect(classifyClipboard(clip("Release : X"))).toEqual({ kind: "text", text: "Release : X" });
  });

  it("routes an image file to the OCR", () => {
    expect(classifyClipboard(clip("", [image]))).toEqual({ kind: "image", file: image });
  });

  it("routes an image offered as a clipboard item", () => {
    const data: ClipboardLike = {
      files: [],
      items: [{ kind: "file", type: "image/png", getAsFile: vi.fn(() => image) }],
      getData: () => "",
    };
    expect(classifyClipboard(data)).toEqual({ kind: "image", file: image });
  });

  it("prefers non-blank text over an image", () => {
    expect(classifyClipboard(clip("abc", [image]))?.kind).toBe("text");
  });

  it("falls back to the image when the text is blank", () => {
    expect(classifyClipboard(clip("  \n", [image]))?.kind).toBe("image");
  });

  it("ignores non-image files and empty clipboards", () => {
    const pdf = new File(["x"], "a.pdf", { type: "application/pdf" });
    expect(classifyClipboard(clip("", [pdf]))).toBeNull();
    expect(classifyClipboard(clip(""))).toBeNull();
  });

  it("leaves native paste alone inside fields", () => {
    expect(isEditableTarget(document.createElement("input"))).toBe(true);
    expect(isEditableTarget(document.createElement("textarea"))).toBe(true);
    expect(isEditableTarget(document.createElement("div"))).toBe(false);
    expect(isEditableTarget(null)).toBe(false);
  });
});
