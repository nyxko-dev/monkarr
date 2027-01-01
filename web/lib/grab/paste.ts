/**
 * Routing of pasted/dropped/selected content: text goes to the JSON parse route,
 * an image to the multipart one.
 */

export type PasteContent =
  | { kind: "text"; text: string }
  | { kind: "image"; file: File };

/** Minimal shape of `DataTransfer` that we read (easy to fake in tests). */
export interface ClipboardLike {
  files?: ArrayLike<File> | null;
  items?: ArrayLike<{ kind: string; type: string; getAsFile(): File | null }> | null;
  getData(format: string): string;
}

function firstImage(data: ClipboardLike): File | null {
  const files = data.files;
  if (files) {
    for (let i = 0; i < files.length; i += 1) {
      const file = files[i];
      if (file && file.type.startsWith("image/")) return file;
    }
  }
  const items = data.items;
  if (items) {
    for (let i = 0; i < items.length; i += 1) {
      const item = items[i];
      if (item && item.kind === "file" && item.type.startsWith("image/")) {
        const file = item.getAsFile();
        if (file) return file;
      }
    }
  }
  return null;
}

/**
 * Decide what a clipboard holds. Non-blank text wins (it is exact and free); otherwise
 * an image is sent to the OCR; otherwise nothing usable.
 */
export function classifyClipboard(data: ClipboardLike): PasteContent | null {
  const text = data.getData("text/plain");
  if (text.trim() !== "") return { kind: "text", text };
  const image = firstImage(data);
  return image ? { kind: "image", file: image } : null;
}

/** True if the event target is a field where a native text paste must be left alone. */
export function isEditableTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  if (target.isContentEditable) return true;
  const tag = target.tagName;
  return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT";
}
