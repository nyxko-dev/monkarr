import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import * as React from "react";
import { describe, expect, it, vi } from "vitest";

import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import { I18nProvider } from "@/lib/i18n/provider";

function Harness({ onOpenChange = vi.fn(), initial = true }: { onOpenChange?: (o: boolean) => void; initial?: boolean }) {
  const [open, setOpen] = React.useState(initial);
  return (
    <I18nProvider>
      <button type="button" onClick={() => setOpen(true)}>opener</button>
      <Dialog
        open={open}
        onOpenChange={(next) => {
          onOpenChange(next);
          setOpen(next);
        }}
      >
        <DialogContent>
          <DialogTitle>Fictional title</DialogTitle>
          <DialogDescription>Fictional description</DialogDescription>
        </DialogContent>
      </Dialog>
    </I18nProvider>
  );
}

describe("native dialog", () => {
  it("is a labelled and described dialog when open", () => {
    render(<Harness />);
    const dialog = screen.getByRole("dialog", { name: "Fictional title" });
    expect(dialog).toHaveAccessibleDescription("Fictional description");
  });

  it("lets a long unbroken text break anywhere instead of widening the dialog", () => {
    render(<Harness />);
    expect(screen.getByRole("dialog", { name: "Fictional title" })).toHaveClass("[overflow-wrap:anywhere]");
  });

  it("renders nothing inside while closed", () => {
    render(<Harness initial={false} />);
    expect(screen.queryByText("Fictional title")).toBeNull();
  });

  it("asks to close on Escape (cancel event) instead of closing by itself", () => {
    const onOpenChange = vi.fn();
    render(<Harness onOpenChange={onOpenChange} />);
    fireEvent(screen.getByRole("dialog"), new Event("cancel", { cancelable: true }));
    expect(onOpenChange).toHaveBeenCalledWith(false);
  });

  it("closes with its close button", async () => {
    const user = userEvent.setup();
    render(<Harness />);
    await user.click(screen.getByRole("button", { name: "Close" }));
    expect(screen.queryByText("Fictional title")).toBeNull();
  });

  it("gives the focus back to the element focused before opening", async () => {
    const user = userEvent.setup();
    render(<Harness initial={false} />);
    const opener = screen.getByRole("button", { name: "opener" });
    await user.click(opener);
    await user.click(screen.getByRole("button", { name: "Close" }));
    expect(opener).toHaveFocus();
  });

  it("does not use Radix Dialog, whose scroll lock injects a <style> refused by the CSP", () => {
    const source = readFileSync(join(process.cwd(), "components/ui/dialog.tsx"), "utf8");
    expect(source).not.toMatch(/from "radix-ui"/);
  });
});
