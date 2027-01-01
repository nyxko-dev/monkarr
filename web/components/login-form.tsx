"use client";

import * as React from "react";
import { useRouter } from "next/navigation";

import { useAuth } from "@/components/auth-provider";
import { Field } from "@/components/field";
import { LanguagePicker } from "@/components/language-picker";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { describeApiError } from "@/lib/api/errors";
import { login } from "@/lib/api/endpoints";
import { APP_VERSION } from "@/lib/app-version";
import { useI18n } from "@/lib/i18n/provider";

export function LoginForm() {
  const i18n = useI18n();
  const { t } = i18n;
  const { state, signedIn } = useAuth();
  const router = useRouter();
  const [username, setUsername] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [failure, setFailure] = React.useState<{ error: unknown } | null>(null);
  const [busy, setBusy] = React.useState(false);

  // Already logged in: nothing to do here.
  React.useEffect(() => {
    if (state.status === "authenticated") router.replace("/grab");
  }, [state.status, router]);

  async function onSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || username === "" || password === "") return;
    setBusy(true);
    setFailure(null);
    try {
      const info = await login(username, password);
      setPassword("");
      signedIn(info);
      router.replace("/grab");
    } catch (caught) {
      setPassword("");
      setFailure({ error: caught });
      setBusy(false);
    }
  }

  return (
    <main className="mx-auto flex min-h-screen max-w-md flex-col justify-center gap-3 px-4 py-10">
      <div className="flex justify-end">
        <LanguagePicker />
      </div>
      <Card className="w-full">
        <CardHeader>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src="/brand/logo-wide-768.webp"
            alt={t("login.logoAlt")}
            width={768}
            height={512}
            className="mb-2 h-auto w-full rounded-lg"
          />
          <CardTitle className="text-2xl">
            Monk<span className="text-primary">arr</span>
          </CardTitle>
          <CardDescription>{t("login.description")}</CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={onSubmit} className="flex flex-col gap-4" noValidate>
            {failure ? (
              <Alert variant="destructive" role="alert">
                <AlertDescription>{describeApiError(failure.error, i18n)}</AlertDescription>
              </Alert>
            ) : null}
            <Field id="username" label={t("login.username")} required>
              {(props) => (
                <Input
                  {...props}
                  name="username"
                  autoComplete="username"
                  autoCapitalize="none"
                  spellCheck={false}
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                />
              )}
            </Field>
            <Field id="password" label={t("login.password")} required>
              {(props) => (
                <Input
                  {...props}
                  name="password"
                  type="password"
                  autoComplete="current-password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                />
              )}
            </Field>
            <Button type="submit" disabled={busy || username === "" || password === ""}>
              {busy ? t("login.submitting") : t("login.submit")}
            </Button>
          </form>
        </CardContent>
      </Card>
      <p className="text-center text-xs text-muted-foreground" data-app-version="">
        {t("login.version", { version: APP_VERSION })}
      </p>
    </main>
  );
}
