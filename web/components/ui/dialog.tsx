"use client";

/**
 * Modal dialog on the native <dialog> element (showModal: inert background, focus kept
 * inside, Escape closes, ::backdrop). Radix Dialog was replaced because its scroll lock
 * injects a <style> element, which the CSP (style-src 'self') refuses (ADR 0011).
 */
import * as React from "react";
import { X } from "lucide-react";

import { useT } from "@/lib/i18n/provider";
import { cn } from "@/lib/utils";

interface DialogContextValue {
  open: boolean;
  setOpen(open: boolean): void;
  titleId: string;
  descriptionId: string;
}

const DialogContext = React.createContext<DialogContextValue | null>(null);

function useDialog(): DialogContextValue {
  const context = React.useContext(DialogContext);
  if (context === null) throw new Error("Dialog parts must be used inside <Dialog>");
  return context;
}

interface DialogProps {
  open: boolean;
  onOpenChange(open: boolean): void;
  children: React.ReactNode;
}

/** Controlled dialog root. */
function Dialog({ open, onOpenChange, children }: DialogProps) {
  const titleId = React.useId();
  const descriptionId = React.useId();
  const value = React.useMemo(
    () => ({ open, setOpen: onOpenChange, titleId, descriptionId }),
    [open, onOpenChange, titleId, descriptionId],
  );
  return <DialogContext.Provider value={value}>{children}</DialogContext.Provider>;
}

/** Event given to `onCloseAutoFocus`: `preventDefault()` keeps the default focus restore from running. */
export interface CloseAutoFocusEvent {
  preventDefault(): void;
}

interface DialogContentProps extends Omit<React.ComponentProps<"dialog">, "open"> {
  /** Called after closing; by default the focus goes back to the element focused before opening. */
  onCloseAutoFocus?(event: CloseAutoFocusEvent): void;
}

function DialogContent({ className, children, onCloseAutoFocus, ...props }: DialogContentProps) {
  const t = useT();
  const { open, setOpen, titleId, descriptionId } = useDialog();
  const ref = React.useRef<HTMLDialogElement>(null);
  const returnFocus = React.useRef<HTMLElement | null>(null);
  const onCloseAutoFocusRef = React.useRef(onCloseAutoFocus);
  React.useEffect(() => {
    onCloseAutoFocusRef.current = onCloseAutoFocus;
  });

  React.useEffect(() => {
    const dialog = ref.current;
    if (dialog === null || !open) return;
    returnFocus.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    // jsdom (tests) has no showModal: the open attribute is enough there.
    if (typeof dialog.showModal === "function") {
      if (!dialog.open) dialog.showModal();
    } else {
      dialog.setAttribute("open", "");
    }
    return () => {
      if (typeof dialog.close === "function" && dialog.open) dialog.close();
      else dialog.removeAttribute("open");
      let prevented = false;
      onCloseAutoFocusRef.current?.({ preventDefault: () => (prevented = true) });
      if (!prevented) returnFocus.current?.focus();
    };
  }, [open]);

  return (
    <dialog
      ref={ref}
      data-slot="dialog-content"
      aria-labelledby={titleId}
      aria-describedby={descriptionId}
      // Escape: let React state drive the closing (keeps `open` the single source of truth).
      onCancel={(event) => {
        event.preventDefault();
        setOpen(false);
      }}
      // A long unbroken value (a release name) breaks anywhere instead of widening the dialog.
      className={cn(
        "m-auto w-[calc(100%-2rem)] [max-width:28rem] gap-4 [overflow-wrap:anywhere] rounded-xl border bg-card p-6 text-card-foreground shadow-lg backdrop:bg-black/70 focus-visible:outline-none open:grid",
        className,
      )}
      {...props}
    >
      {open ? (
        <>
          {children}
          <button
            type="button"
            onClick={() => setOpen(false)}
            className="absolute top-4 right-4 rounded-md p-1 text-muted-foreground hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
            aria-label={t("common.close")}
          >
            <X className="size-4" aria-hidden="true" />
          </button>
        </>
      ) : null}
    </dialog>
  );
}

function DialogTitle({ className, ...props }: React.ComponentProps<"h2">) {
  const { titleId } = useDialog();
  return <h2 id={titleId} data-slot="dialog-title" className={cn("text-lg font-semibold", className)} {...props} />;
}

function DialogDescription({ className, ...props }: React.ComponentProps<"p">) {
  const { descriptionId } = useDialog();
  return (
    <p
      id={descriptionId}
      data-slot="dialog-description"
      className={cn("text-sm text-muted-foreground", className)}
      {...props}
    />
  );
}

export { Dialog, DialogContent, DialogDescription, DialogTitle };
