import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { AppShell } from "@/tests/support/harness";
import { AuthProvider } from "@/components/auth-provider";
import { LanguagePicker } from "@/components/language-picker";
import { LoginForm } from "@/components/login-form";
import { I18nProvider, useT } from "@/lib/i18n/provider";
import { LOCALE_STORAGE_KEY } from "@/lib/i18n/translate";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
  usePathname: () => "/grab",
}));

const json = (body: unknown) =>
  new Response(JSON.stringify(body), { headers: { "Content-Type": "application/json" } });

beforeEach(() => {
  window.localStorage.clear();
  document.documentElement.lang = "";
  document.title = "";
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => json({ authenticated: false, username: null, csrf_token: null })),
  );
});
afterEach(() => vi.unstubAllGlobals());

function Sample() {
  const t = useT();
  return <p>{t("shell.signOut")}</p>;
}

/** Pick a language in the login page picker (labelled "Language" or "Langue"). */
async function choose(code: string) {
  await userEvent.selectOptions(screen.getByRole("combobox", { name: /^(Language|Langue)$/ }), code);
}

function renderSample() {
  return render(
    <I18nProvider>
      <LanguagePicker />
      <Sample />
    </I18nProvider>,
  );
}

describe("active language", () => {
  it("is English when nothing is stored", () => {
    renderSample();
    expect(screen.getByText("Sign out")).toBeInTheDocument();
    expect(document.documentElement.lang).toBe("en");
  });

  it("is the stored language when it is valid", () => {
    window.localStorage.setItem(LOCALE_STORAGE_KEY, "fr");
    renderSample();
    expect(screen.getByText("Se déconnecter")).toBeInTheDocument();
  });

  it("falls back to English when the stored value is invalid", () => {
    window.localStorage.setItem(LOCALE_STORAGE_KEY, "de");
    renderSample();
    expect(screen.getByText("Sign out")).toBeInTheDocument();
    expect(document.documentElement.lang).toBe("en");
  });

  it("does not follow the browser language", () => {
    vi.spyOn(window.navigator, "language", "get").mockReturnValue("fr-FR");
    renderSample();
    expect(screen.getByText("Sign out")).toBeInTheDocument();
  });

  it("switches the visible texts when the language is changed", async () => {
    renderSample();
    await choose("fr");
    expect(screen.getByText("Se déconnecter")).toBeInTheDocument();
    expect(screen.queryByText("Sign out")).toBeNull();
  });

  it("updates <html lang> when the language is changed", async () => {
    renderSample();
    await choose("fr");
    expect(document.documentElement.lang).toBe("fr");
    await choose("en");
    expect(document.documentElement.lang).toBe("en");
  });

  it("persists the choice under monkarr.locale and nothing else", async () => {
    renderSample();
    await choose("fr");
    expect(window.localStorage.getItem("monkarr.locale")).toBe("fr");
    expect(window.localStorage).toHaveLength(1);
  });

  it("keeps working when the storage refuses writes", async () => {
    const refuse = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("denied", "SecurityError");
    });
    renderSample();
    await choose("fr");
    expect(screen.getByText("Se déconnecter")).toBeInTheDocument();
    // A later successful write takes over again (and leaves no in-memory override behind).
    refuse.mockRestore();
    await choose("en");
    expect(screen.getByText("Sign out")).toBeInTheDocument();
    expect(window.localStorage.getItem(LOCALE_STORAGE_KEY)).toBe("en");
  });

  it("leaves the document title alone when the language changes", async () => {
    document.title = "Monkarr";
    renderSample();
    await choose("fr");
    expect(document.title).toBe("Monkarr");
  });
});

describe("language picker", () => {
  it("is a select labelled Language", () => {
    renderSample();
    expect(screen.getByRole("combobox", { name: "Language" })).toBeInTheDocument();
  });

  it("lists every language under its own name, tagged with its lang", () => {
    renderSample();
    const options = screen.getAllByRole("option");
    expect(options.map((option) => option.textContent)).toEqual(["English", "Français"]);
    expect(options.map((option) => option.getAttribute("lang"))).toEqual(["en", "fr"]);
  });

  it("shows the current language as selected", async () => {
    renderSample();
    expect(screen.getByRole("option", { name: "English" })).toHaveProperty("selected", true);
    await choose("fr");
    expect(screen.getByRole("option", { name: "Français" })).toHaveProperty("selected", true);
  });

  it("is reachable with the keyboard (a native select, operated by the browser)", async () => {
    renderSample();
    const user = userEvent.setup();
    await user.tab();
    expect(screen.getByRole("combobox", { name: "Language" })).toHaveFocus();
  });

  it("is translated: the label follows the language", async () => {
    renderSample();
    await choose("fr");
    expect(screen.getByRole("combobox", { name: "Langue" })).toBeInTheDocument();
  });

  it("is present on the login page", async () => {
    render(
      <I18nProvider>
        <AuthProvider>
          <LoginForm />
        </AuthProvider>
      </I18nProvider>,
    );
    expect(screen.getByRole("combobox", { name: "Language" })).toBeInTheDocument();
    await act(async () => {});
  });

  it("is not a standalone item of the app shell header (it is in the account menu)", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => json({ authenticated: true, username: "admin", csrf_token: "t" })),
    );
    render(
      <I18nProvider>
        <AuthProvider>
          <AppShell>
            <p>content</p>
          </AppShell>
        </AuthProvider>
      </I18nProvider>,
    );
    const header = screen.getByRole("banner");
    expect(await screen.findByText("admin")).toBeInTheDocument();
    expect(header.querySelector("select")).toBeNull();
  });

  it("switches the app shell navigation to French", async () => {
    window.localStorage.setItem(LOCALE_STORAGE_KEY, "fr");
    render(
      <I18nProvider>
        <AuthProvider>
          <AppShell>
            <p>content</p>
          </AppShell>
        </AuthProvider>
      </I18nProvider>,
    );
    expect(screen.getByRole("navigation", { name: "Navigation principale" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Nouveau téléchargement" })).toBeInTheDocument();
    await act(async () => {});
  });

  it("re-translates an error already on screen when the language changes", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(json({ authenticated: false, username: null, csrf_token: null }))
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ error: { code: "invalid_credentials", message: "x" } }), {
          status: 401,
          headers: { "Content-Type": "application/json" },
        }),
      );
    vi.stubGlobal("fetch", fetchMock);
    const user = userEvent.setup();
    render(
      <I18nProvider>
        <AuthProvider>
          <LoginForm />
        </AuthProvider>
      </I18nProvider>,
    );
    await user.type(screen.getByLabelText(/Username/), "admin");
    await user.type(screen.getByLabelText(/Password/), "pw");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("Incorrect username or password.")).toBeInTheDocument();
    await user.selectOptions(screen.getByRole("combobox", { name: "Language" }), "fr");
    expect(screen.getByText("Identifiant ou mot de passe incorrect.")).toBeInTheDocument();
  });
});
