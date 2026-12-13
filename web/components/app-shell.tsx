"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";

import { ListOrdered, Menu, Rss, Search, Settings, X } from "lucide-react";

import { AccountMenu } from "@/components/account-menu";
import { Badge } from "@/components/ui/badge";
import { useQueue } from "@/components/queue/queue-provider";
import { useT } from "@/lib/i18n/provider";
import { cn } from "@/lib/utils";

const GRAB_HREF = "/grab";
const FEEDS_HREF = "/feeds";
const QUEUE_HREF = "/queue";
const SETTINGS_HREF = "/settings";
const SIDEBAR_ID = "app-sidebar";
/** Breakpoint from which the side menu is always shown (Tailwind `lg`). */
const DESKTOP_QUERY = "(min-width: 64rem)";

const NAV_LINK =
  "flex items-center gap-3 rounded-md px-3 py-2 text-sm font-medium transition-colors hover:bg-accent";
const ICON = "size-4 shrink-0";

function isOn(pathname: string, href: string): boolean {
  return pathname === href || pathname === `${href}/`;
}

function linkClass(active: boolean): string {
  return cn(
    NAV_LINK,
    active ? "bg-accent text-accent-foreground" : "text-muted-foreground",
  );
}

/**
 * Open state of the side menu on small screens (a drawer over the page). Escape and any route
 * change close it, focus goes back to the menu button, the page behind cannot scroll, and the
 * drawer closes by itself when the window grows to the desktop layout (where it is always shown).
 */
function useDrawer(
  pathname: string,
  buttonRef: React.RefObject<HTMLButtonElement | null>,
) {
  const [open, setOpen] = React.useState(false);
  const [lastPath, setLastPath] = React.useState(pathname);
  if (lastPath !== pathname) {
    setLastPath(pathname);
    setOpen(false);
  }

  const close = React.useCallback(() => {
    setOpen(false);
    buttonRef.current?.focus();
  }, [buttonRef]);

  React.useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") close();
    };
    document.addEventListener("keydown", onKey);
    document.body.classList.add("overflow-hidden");
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.classList.remove("overflow-hidden");
    };
  }, [open, close]);

  React.useEffect(() => {
    if (typeof window.matchMedia !== "function") return;
    const query = window.matchMedia(DESKTOP_QUERY);
    const onChange = () => {
      if (query.matches) setOpen(false);
    };
    query.addEventListener("change", onChange);
    return () => query.removeEventListener("change", onChange);
  }, []);

  return { open, setOpen, close };
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const t = useT();
  const pathname = usePathname();
  const { activeCount } = useQueue();
  const menuButton = React.useRef<HTMLButtonElement>(null);
  const firstLink = React.useRef<HTMLAnchorElement>(null);
  const drawer = useDrawer(pathname, menuButton);
  const onGrabPage = isOn(pathname, GRAB_HREF);
  const onFeedsPage = isOn(pathname, FEEDS_HREF);
  const onQueuePage = isOn(pathname, QUEUE_HREF);
  const onSettingsPage = isOn(pathname, SETTINGS_HREF);

  React.useEffect(() => {
    if (drawer.open) firstLink.current?.focus();
  }, [drawer.open]);

  return (
    <div className="flex min-h-screen flex-col">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:absolute focus:top-2 focus:left-2 focus:z-50 focus:rounded-md focus:bg-primary focus:px-3 focus:py-2 focus:text-primary-foreground"
      >
        {t("shell.skip")}
      </a>
      {/* Fixed at the top while scrolling (sticky: stays in the flow, no content hidden at load). */}
      <header className="sticky top-0 z-40 h-16 border-b bg-card">
        <div className="flex h-full items-center gap-3 px-4 sm:px-6 lg:px-8">
          <button
            ref={menuButton}
            type="button"
            aria-controls={SIDEBAR_ID}
            aria-expanded={drawer.open}
            aria-label={t(drawer.open ? "shell.menuClose" : "shell.menuOpen")}
            onClick={() => drawer.setOpen(!drawer.open)}
            className="-ml-2 rounded-md p-2 text-muted-foreground hover:bg-accent hover:text-accent-foreground lg:hidden"
          >
            <Menu aria-hidden="true" className="size-5" />
          </button>
          <span className="flex flex-1 items-center">
            {/* Logo and name lead to the search page (its accessible name is the visible "Monkarr"). */}
            <Link
              href="/grab"
              data-testid="brand-home"
              className="-ml-1 inline-flex items-center gap-2 rounded-md px-1 text-lg font-semibold tracking-tight outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              {/* Decorative: the name is written next to it. Plain <img>: static export, no optimizer. */}
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src="/brand/logo-256.webp"
                alt=""
                width={32}
                height={32}
                className="size-8 rounded-md"
              />
              <span>
                Monk<span className="text-primary">arr</span>
              </span>
            </Link>
          </span>
          <AccountMenu />
        </div>
      </header>
      <div className="flex flex-1">
        {drawer.open ? (
          <button
            type="button"
            tabIndex={-1}
            aria-label={t("shell.menuClose")}
            data-testid="sidebar-backdrop"
            onClick={drawer.close}
            className="fixed inset-0 z-40 bg-black/60 lg:hidden"
          />
        ) : null}
        {/* Static on large screens (below the header, sticky); a dismissable drawer on small ones. */}
        <aside
          id={SIDEBAR_ID}
          aria-label={t("shell.sidebarAria")}
          data-state={drawer.open ? "open" : "closed"}
          className={cn(
            "w-60 shrink-0 flex-col border-r bg-card lg:sticky lg:top-16 lg:z-auto lg:flex lg:h-[calc(100dvh-4rem)]",
            drawer.open
              ? "fixed inset-y-0 left-0 z-50 flex shadow-xl"
              : "hidden",
          )}
        >
          <div className="flex h-16 items-center justify-end border-b px-3 lg:hidden">
            <button
              type="button"
              aria-label={t("shell.menuClose")}
              onClick={drawer.close}
              className="rounded-md p-2 text-muted-foreground hover:bg-accent hover:text-accent-foreground"
            >
              <X aria-hidden="true" className="size-5" />
            </button>
          </div>
          <nav
            aria-label={t("shell.navAria")}
            className="flex flex-1 flex-col gap-1 p-3"
          >
            <Link
              ref={firstLink}
              href={GRAB_HREF}
              aria-current={onGrabPage ? "page" : undefined}
              onClick={() => drawer.setOpen(false)}
              className={linkClass(onGrabPage)}
            >
              <Search aria-hidden="true" className={ICON} />
              {t("shell.navGrab")}
            </Link>
            <Link
              href={FEEDS_HREF}
              aria-current={onFeedsPage ? "page" : undefined}
              onClick={() => drawer.setOpen(false)}
              className={linkClass(onFeedsPage)}
            >
              <Rss aria-hidden="true" className={ICON} />
              {t("shell.navFeeds")}
            </Link>
            <Link
              href={QUEUE_HREF}
              aria-current={onQueuePage ? "page" : undefined}
              aria-label={
                activeCount > 0
                  ? t("shell.navQueueActive", { count: activeCount })
                  : undefined
              }
              onClick={() => drawer.setOpen(false)}
              className={linkClass(onQueuePage)}
            >
              <ListOrdered aria-hidden="true" className={ICON} />
              <span className="flex-1">{t("shell.navQueue")}</span>
              {activeCount > 0 ? (
                <Badge
                  variant="default"
                  aria-hidden="true"
                  data-testid="queue-badge"
                >
                  {activeCount}
                </Badge>
              ) : null}
            </Link>
            {/* Last entry, pushed to the bottom of the menu. */}
            <Link
              href={SETTINGS_HREF}
              aria-current={onSettingsPage ? "page" : undefined}
              onClick={() => drawer.setOpen(false)}
              className={cn(linkClass(onSettingsPage), "mt-auto")}
            >
              <Settings aria-hidden="true" className={ICON} />
              {t("shell.navSettings")}
            </Link>
          </nav>
        </aside>
        <main
          id="main"
          tabIndex={-1}
          inert={drawer.open}
          className="w-full min-w-0 flex-1 px-4 py-6 outline-none sm:px-6 lg:px-8"
        >
          {children}
        </main>
      </div>
    </div>
  );
}
