"use client";

import * as React from "react";

import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import { getAbout } from "@/lib/api/endpoints";
import type { AboutInfo } from "@/lib/api/types";
import { useT } from "@/lib/i18n/provider";
import { NZB_MONKEY_GO_URL, SOURCE_CODE_LABEL, SOURCE_CODE_URL } from "@/lib/project";

type AboutState = { kind: "loading" } | { kind: "ready"; info: AboutInfo } | { kind: "error" };

interface AboutDialogProps {
  open: boolean;
  onOpenChange(open: boolean): void;
  /** Element that gets the focus back on close (the dialog has no trigger of its own). */
  restoreFocusTo?: React.RefObject<HTMLElement | null>;
}

/**
 * "About" dialog: shows the author and the application version (author first) read by the server from
 * pyproject.toml (the CI writes the git tag into it, ADR 0009), the link to the source code, then,
 * after a separator, the nzb-monkey-go version, linked to its repository.
 * Controlled and trigger-less: it is opened from the account menu, and lives outside of it so
 * the closing menu cannot unmount it nor fight over the focus.
 */
export function AboutDialog({ open, onOpenChange: setOpen, restoreFocusTo }: AboutDialogProps) {
  const t = useT();
  const [state, setState] = React.useState<AboutState>({ kind: "loading" });

  const onOpenChange = (next: boolean) => {
    if (next) setState({ kind: "loading" });
    setOpen(next);
  };

  React.useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    getAbout(controller.signal)
      .then((info) => setState({ kind: "ready", info }))
      .catch(() => {
        if (!controller.signal.aborted) setState({ kind: "error" });
      });
    return () => controller.abort();
  }, [open]);

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent
        onCloseAutoFocus={(event) => {
          if (restoreFocusTo?.current) {
            event.preventDefault();
            restoreFocusTo.current.focus();
          }
        }}
      >
        <div className="flex items-center gap-3">
          {/* Decorative: the name is written next to it. Plain <img>: static export, no optimizer. */}
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src="/brand/logo-256.webp" alt="" width={48} height={48} className="rounded-lg" />
          <DialogTitle>
            Monk<span className="text-primary">arr</span>
          </DialogTitle>
        </div>
        <DialogDescription>
          {t("about.description")}
        </DialogDescription>
        <div aria-live="polite">
          {state.kind === "loading" ? <p className="text-sm text-muted-foreground">{t("common.loading")}</p> : null}
          {state.kind === "error" ? (
            <p className="text-sm text-destructive">{t("about.error")}</p>
          ) : null}
          {state.kind === "ready" ? (
            // Two lists sharing one grid (subgrid), so that both columns line up across the separator.
            <div className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-3 text-sm">
              <dl className="col-span-2 grid grid-cols-subgrid gap-y-2">
                {state.info.author ? (
                  <>
                    <dt className="text-muted-foreground">{t("about.author")}</dt>
                    <dd data-testid="app-author">{state.info.author}</dd>
                  </>
                ) : null}
                <dt className="text-muted-foreground">{t("about.version")}</dt>
                <dd className="font-mono" data-testid="app-version">
                  {state.info.version}
                </dd>
                <dt className="text-muted-foreground">{t("about.source")}</dt>
                <dd className="min-w-0">
                  <a
                    href={SOURCE_CODE_URL}
                    target="_blank"
                    rel="noopener noreferrer"
                    data-testid="app-source"
                    className="break-all text-primary underline-offset-4 hover:underline focus-visible:underline"
                  >
                    {SOURCE_CODE_LABEL}
                    <span className="sr-only"> {t("about.newTab")}</span>
                  </a>
                </dd>
              </dl>
              <hr data-testid="about-separator" className="col-span-2 border-border" />
              <dl className="col-span-2 grid grid-cols-subgrid gap-y-2">
                <dt className="text-muted-foreground">nzb-monkey-go</dt>
                <dd className="min-w-0">
                  <a
                    href={NZB_MONKEY_GO_URL}
                    target="_blank"
                    rel="noopener noreferrer"
                    data-testid="nzb-monkey-go-version"
                    className="font-mono text-primary underline-offset-4 hover:underline focus-visible:underline"
                  >
                    {state.info.nzb_monkey_go_version}
                    <span className="sr-only"> {t("about.newTab")}</span>
                  </a>
                </dd>
              </dl>
            </div>
          ) : null}
        </div>
      </DialogContent>
    </Dialog>
  );
}
