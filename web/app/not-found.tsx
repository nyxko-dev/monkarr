"use client";

import Link from "next/link";

import { useT } from "@/lib/i18n/provider";

export default function NotFound() {
  const t = useT();
  return (
    <main className="mx-auto mt-24 max-w-md space-y-4 p-6 text-center">
      <h1 className="text-2xl font-semibold">{t("notFound.heading")}</h1>
      <p className="text-muted-foreground">{t("notFound.message")}</p>
      <Link href="/grab" className="text-primary underline underline-offset-4">
        {t("notFound.back")}
      </Link>
    </main>
  );
}
