"use client";

import * as React from "react";
import { KeyRound } from "lucide-react";

import { Field } from "@/components/field";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { changePassword } from "@/lib/api/endpoints";
import { describeProblem } from "@/lib/api/errors";
import { useI18n } from "@/lib/i18n/provider";
import { issueMessage } from "@/lib/issue-messages";
import { checkNewPassword, MAX_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH } from "@/lib/validation";

interface ChangePasswordDialogProps {
  open: boolean;
  onOpenChange(open: boolean): void;
  /** Element that gets the focus back on close (the dialog has no trigger of its own). */
  restoreFocusTo?: React.RefObject<HTMLElement | null>;
}

/**
 * "Change password" dialog, opened from the account menu (it lives outside the menu, like the
 * About dialog). The form state is dropped when it closes: a typed password never lingers.
 */
export function ChangePasswordDialog({ open, onOpenChange, restoreFocusTo }: ChangePasswordDialogProps) {
  const t = useI18n().t;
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
        <DialogTitle>{t("security.aria")}</DialogTitle>
        <DialogDescription>
          {t("security.intro", { min: String(MIN_PASSWORD_LENGTH), max: String(MAX_PASSWORD_LENGTH) })}
        </DialogDescription>
        {open ? <ChangePasswordForm /> : null}
      </DialogContent>
    </Dialog>
  );
}

function ChangePasswordForm() {
  const i18n = useI18n();
  const { t } = i18n;
  const [current, setCurrent] = React.useState("");
  const [next, setNext] = React.useState("");
  const [confirm, setConfirm] = React.useState("");
  const [showErrors, setShowErrors] = React.useState(false);
  const [busy, setBusy] = React.useState(false);
  const [done, setDone] = React.useState(false);
  const [failure, setFailure] = React.useState<{ error: unknown } | null>(null);

  const issue = checkNewPassword(current, next, confirm);
  const currentMissing = current === "";
  const problem = failure ? describeProblem(failure.error, i18n) : null;

  async function onSubmit(event: React.FormEvent) {
    event.preventDefault();
    setShowErrors(true);
    setDone(false);
    setFailure(null);
    if (issue || currentMissing) return;
    setBusy(true);
    try {
      await changePassword({
        current_password: current,
        new_password: next,
        confirm_password: confirm,
      });
      setCurrent("");
      setNext("");
      setConfirm("");
      setShowErrors(false);
      setDone(true);
    } catch (error) {
      setCurrent("");
      setFailure({ error });
    } finally {
      setBusy(false);
    }
  }

  // Which issue belongs to which input.
  const nextError = showErrors && issue && issue !== "mismatch" && issue !== "unchanged" ? issue : null;
  const confirmError = showErrors && issue === "mismatch" ? issue : null;
  const unchangedError = showErrors && issue === "unchanged" ? issue : null;

  return (
    <form onSubmit={onSubmit} noValidate aria-label={t("security.aria")} className="flex flex-col gap-5">
      <Field
        id="current-password"
        label={t("security.current")}
        required
        error={showErrors && currentMissing ? issueMessage("required", i18n) : null}
      >
        {(props) => (
          <Input
            {...props}
            type="password"
            autoComplete="current-password"
            value={current}
            onChange={(e) => setCurrent(e.target.value)}
          />
        )}
      </Field>
      <Field
        id="new-password"
        label={t("security.new")}
        required
        error={
          nextError
            ? issueMessage(nextError, i18n)
            : unchangedError
              ? issueMessage(unchangedError, i18n)
              : null
        }
      >
        {(props) => (
          <Input
            {...props}
            type="password"
            autoComplete="new-password"
            value={next}
            onChange={(e) => setNext(e.target.value)}
          />
        )}
      </Field>
      <Field
        id="confirm-password"
        label={t("security.confirm")}
        required
        error={confirmError ? issueMessage(confirmError, i18n) : null}
      >
        {(props) => (
          <Input
            {...props}
            type="password"
            autoComplete="new-password"
            value={confirm}
            onChange={(e) => setConfirm(e.target.value)}
          />
        )}
      </Field>
      {problem ? (
        <Alert variant="destructive" role="alert">
          <AlertDescription>
            <p className="font-semibold">{problem.message}</p>
            {problem.details.map((line) => (
              <p key={line}>{line}</p>
            ))}
          </AlertDescription>
        </Alert>
      ) : null}
      <div role="status" aria-live="polite">
        {done ? (
          <Alert variant="success">
            <AlertDescription>{t("security.done")}</AlertDescription>
          </Alert>
        ) : null}
      </div>
      <div>
        <Button type="submit" disabled={busy}>
          <KeyRound aria-hidden="true" />
          {busy ? t("security.submitting") : t("security.submit")}
        </Button>
      </div>
    </form>
  );
}
