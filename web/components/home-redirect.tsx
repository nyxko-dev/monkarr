"use client";

import * as React from "react";
import { useRouter } from "next/navigation";

import { useAuth } from "@/components/auth-provider";
import { useT } from "@/lib/i18n/provider";

/** `/` has no content of its own: go to the app or to the login page once the session is known. */
export function HomeRedirect() {
  const { state } = useAuth();
  const router = useRouter();
  const t = useT();
  React.useEffect(() => {
    if (state.status === "authenticated") router.replace("/grab");
    else if (state.status === "anonymous") router.replace("/login");
  }, [state.status, router]);
  return (
    <p role="status" className="mt-24 text-center text-muted-foreground">
      {t("common.loading")}
    </p>
  );
}
