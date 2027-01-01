"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { ChevronDown, Info, KeyRound, Languages, LogOut, User } from "lucide-react";

import { AboutDialog } from "@/components/about-dialog";
import { useAuth } from "@/components/auth-provider";
import { ChangePasswordDialog } from "@/components/change-password-dialog";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuSub,
  DropdownMenuSubContent,
  DropdownMenuSubTrigger,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { logout } from "@/lib/api/endpoints";
import { useI18n } from "@/lib/i18n/provider";
import { localeDefinition } from "@/lib/i18n/locales";
import { isLocale, LOCALES } from "@/lib/i18n/translate";

/**
 * Account dropdown of the header: user name, a "Language" submenu (the languages as radio
 * items), Change password, About and Sign out (Settings is in the side menu).
 * The dialogs are controlled from here and rendered next to the menu (not inside an item).
 */
export function AccountMenu() {
  const { t, locale, setLocale } = useI18n();
  const { state, signedOut } = useAuth();
  const router = useRouter();
  const [busy, setBusy] = React.useState(false);
  const [aboutOpen, setAboutOpen] = React.useState(false);
  const [passwordOpen, setPasswordOpen] = React.useState(false);
  const triggerRef = React.useRef<HTMLButtonElement>(null);
  const dialogRequested = React.useRef(false); // a dialog takes the focus when the menu closes

  if (state.status !== "authenticated") return null;
  const username = state.username;

  async function onLogout() {
    setBusy(true);
    try {
      await logout();
    } catch {
      // The session is dropped client-side either way; a stale server session expires by itself.
    }
    signedOut();
    router.replace("/login");
  }

  return (
    <>
      {/* Non-modal: the modal mode locks scrolling by injecting a <style> element, which the
          CSP (style-src 'self') refuses. */}
      <DropdownMenu modal={false}>
        <DropdownMenuTrigger asChild>
          <Button
            ref={triggerRef}
            variant="outline"
            size="sm"
            aria-label={t("shell.account", { name: username })}
            className="min-w-0"
          >
            <User aria-hidden="true" />
            <span className="w-auto truncate [max-width:10rem]">
              {username}
            </span>
            <ChevronDown aria-hidden="true" />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent
          align="end"
          onCloseAutoFocus={(event) => {
            // The dialog takes the focus itself; do not fight it with the trigger.
            if (dialogRequested.current) {
              dialogRequested.current = false;
              event.preventDefault();
            }
          }}
        >
          <DropdownMenuLabel className="truncate">{username}</DropdownMenuLabel>
          <DropdownMenuSeparator />
          <DropdownMenuSub>
            <DropdownMenuSubTrigger>
              <Languages aria-hidden="true" />
              {t("language.label")}
              <span className="flex-1 pl-4 text-right text-xs text-muted-foreground" lang={locale}>
                {localeDefinition(locale).name}
              </span>
            </DropdownMenuSubTrigger>
            <DropdownMenuSubContent>
              <DropdownMenuRadioGroup
                value={locale}
                onValueChange={(value) => {
                  if (isLocale(value)) setLocale(value);
                }}
                aria-label={t("language.label")}
              >
                {LOCALES.map((item) => (
                  <DropdownMenuRadioItem key={item.code} value={item.code} lang={item.code}>
                    {item.name}
                    <span aria-hidden="true" className="ml-auto text-xs text-muted-foreground">
                      {item.short}
                    </span>
                  </DropdownMenuRadioItem>
                ))}
              </DropdownMenuRadioGroup>
            </DropdownMenuSubContent>
          </DropdownMenuSub>
          <DropdownMenuSeparator />
          <DropdownMenuItem
            onSelect={() => {
              dialogRequested.current = true;
              setPasswordOpen(true);
            }}
          >
            <KeyRound aria-hidden="true" />
            {t("security.aria")}
          </DropdownMenuItem>
          <DropdownMenuItem
            onSelect={() => {
              dialogRequested.current = true;
              setAboutOpen(true);
            }}
          >
            <Info aria-hidden="true" />
            {t("about.button")}
          </DropdownMenuItem>
          <DropdownMenuSeparator />
          <DropdownMenuItem disabled={busy} onSelect={() => void onLogout()}>
            <LogOut aria-hidden="true" />
            {t("shell.signOut")}
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
      <ChangePasswordDialog open={passwordOpen} onOpenChange={setPasswordOpen} restoreFocusTo={triggerRef} />
      <AboutDialog open={aboutOpen} onOpenChange={setAboutOpen} restoreFocusTo={triggerRef} />
    </>
  );
}
