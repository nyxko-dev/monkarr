import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AboutDialog } from "@/components/about-dialog";
import { GrabPage } from "@/tests/support/harness";
import { LoginForm } from "@/components/login-form";
import { SettingsPage } from "@/components/settings/settings-page";
import { AuthProvider } from "@/components/auth-provider";
import { ApiError } from "@/lib/api/client";
import { describeApiError, describeDiagnostic, describeValidationDetails, formatWait } from "@/lib/api/errors";
import type { ParseResponse, PublicSettings } from "@/lib/api/types";
import { issueMessage } from "@/lib/issue-messages";
import { I18nProvider } from "@/lib/i18n/provider";
import { LOCALE_STORAGE_KEY, translatorFor } from "@/lib/i18n/translate";
import { DEFAULT_LABELS } from "@/lib/settings/parsing";

const endpoints = vi.hoisted(() => ({
  parseText: vi.fn(),
  parseImage: vi.fn(),
  createQueueItem: vi.fn(),
  getSettings: vi.fn(),
  updateSettings: vi.fn(),
  testUsenet: vi.fn(),
  testNzbget: vi.fn(),
  changePassword: vi.fn(),
  getAbout: vi.fn(),
  getSession: vi.fn(),
  login: vi.fn(),
  logout: vi.fn(),
}));
vi.mock("@/lib/api/endpoints", () => endpoints);
vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
  usePathname: () => "/grab",
}));

const fr = translatorFor("fr");
/** French typography uses non-breaking spaces; compare with plain spaces. */
const plain = (text: string) => text.replace(/\u00a0/g, " ");

const PARSED: ParseResponse = {
  ocr_text: null,
  fields: {
    subject: "SUJET-FICTIF-EXEMPLE-000", title: null, groups: ["alt.binaries.example"],
    poster: "poster@example.invalid", post_age: "41 jours, 07h00m", post_date: "05.12.2025", post_timestamp: null, post_time: null,
    category_label: "Séries fictives", category_target: "sonarr", display_title: null,
    languages: null, source: "labels", warnings: ["category_unresolved"],
  },
};

const SETTINGS: PublicSettings = {
  usenet: { host: "news.example.invalid", port: 563, ssl: true, username: "user", password: { configured: true }, connections: 4 },
  nzbget: { host: "nzbget", port: 6789, ssl: false, username: null, password: { configured: false }, api_profile: "auto" },
  download_client: { active: "nzbget" },
  sabnzbd: { host: "sabnzbd", port: 8080, ssl: false, url_base: "", api_key: { configured: false }, api_profile: "auto" },
  categories: { sonarr_category: "tv", radarr_category: "movies", rules: [{ pattern: "*Séries*", target: "sonarr", client_category: null }] },
  search_window: { timestamp_hours_back: 1, timestamp_hours_forward: 1, day_hours_back: 6, day_hours_forward: 6, overview_timeout: 15, overview_retries: 3 },
  indexer: { api_key_configured: false, public_url: null, rss_cache_seconds: 300 },
  queue: { history_days: 30 }, byparr: { url: null, timeout_seconds: 60 },
  labels: DEFAULT_LABELS,
  exclusions: { entries: [] },
};

beforeEach(() => {
  Object.values(endpoints).forEach((m) => m.mockReset());
  window.localStorage.clear();
  window.localStorage.setItem(LOCALE_STORAGE_KEY, "fr");
  endpoints.getSettings.mockResolvedValue(SETTINGS);
  endpoints.getSession.mockResolvedValue({ authenticated: false, username: null, csrf_token: null });
});

describe("French rendering", () => {
  it("renders the grab page in French", async () => {
    const user = userEvent.setup();
    render(<I18nProvider><GrabPage /></I18nProvider>);
    expect(screen.getByRole("heading", { level: 1, name: "Nouveau téléchargement" })).toBeInTheDocument();
    expect(screen.getByRole("group", { name: "Zone de collage" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Analyser le texte" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Saisir les champs à la main" }));
    expect(screen.getByLabelText(/Nom à chercher dans les groupes/)).toBeInTheDocument();
    expect(screen.getByPlaceholderText("JJ.MM.AAAA")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Ajouter à la file" })).toBeDisabled();
  });

  it("keeps the forum labels of the placeholder as data", () => {
    render(<I18nProvider><GrabPage /></I18nProvider>);
    expect(screen.getByPlaceholderText(/Collez ici le texte du forum, par exemple Titre : … \/ Release : …/)).toBeInTheDocument();
  });

  it("shows French parser warnings and the French post age line after a parse", async () => {
    endpoints.parseText.mockResolvedValue(PARSED);
    const user = userEvent.setup();
    render(<I18nProvider><GrabPage /></I18nProvider>);
    await user.type(screen.getByLabelText(/Ou collez/), "Release : X");
    await user.click(screen.getByRole("button", { name: "Analyser le texte" }));
    const warnings = await screen.findByRole("status", { name: "Avertissements de lecture" });
    expect(within(warnings).getByText(/Catégorie du forum inconnue/)).toBeInTheDocument();
    expect(screen.getByText("Âge du post : 41 jours, 07h00m → 05.12.2025")).toBeInTheDocument();
  });

  it("renders the post time field and both hints in French", async () => {
    endpoints.parseText.mockResolvedValue({
      ...PARSED,
      fields: { ...PARSED.fields, post_time: "14:05", warnings: ["post_time_from_age"] },
    });
    const user = userEvent.setup();
    render(<I18nProvider><GrabPage /></I18nProvider>);
    await user.click(screen.getByRole("button", { name: "Saisir les champs à la main" }));
    expect(screen.getByLabelText(/Heure du post/)).toHaveValue("");
    expect(screen.getByText("Pas d’heure : la journée entière est recherchée (± 6 h).")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /^Source/ })); // back to step 1
    await user.type(screen.getByLabelText(/Ou collez/), "Release : X");
    await user.click(screen.getByRole("button", { name: "Analyser le texte" }));
    expect(await screen.findByText(/Recherche de 13:05 à 15:05 \(heure ± 1 h, Europe\/Zurich, UTC\+01:00\)\./)).toBeInTheDocument();
    expect(screen.getByText(/estimée à partir de l’âge du post/)).toBeInTheDocument();
  });

  it("maps a post_timestamp_mismatch detail to a French message", () => {
    const lines = describeValidationDetails(
      new ApiError(422, "validation_error", "m", {
        details: [{ loc: ["body", "post_timestamp"], type: "post_timestamp_mismatch", msg: "post timestamp does not match the post date" }],
      }),
      fr,
    );
    expect(plain(lines.join(" "))).toMatch(/Heure du post : ne correspond pas à la date du post/);
  });

  it("lists the missing fields in French", async () => {
    const user = userEvent.setup();
    render(<I18nProvider><GrabPage /></I18nProvider>);
    await user.click(screen.getByRole("button", { name: "Saisir les champs à la main" }));
    expect(screen.getByText(/À compléter ou corriger : nom à chercher, groupes, date du post\./)).toBeInTheDocument();
  });

  it("shows a French message when the parse request fails", async () => {
    endpoints.parseText.mockRejectedValue(new ApiError(503, "ocr_busy", "x"));
    const user = userEvent.setup();
    render(<I18nProvider><GrabPage /></I18nProvider>);
    await user.type(screen.getByLabelText(/Ou collez/), "Release : X");
    await user.click(screen.getByRole("button", { name: "Analyser le texte" }));
    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent("Le moteur OCR est occupé. Réessayez dans quelques secondes."),
    );
  });

  it("renders the settings page in French", async () => {
    render(<I18nProvider><SettingsPage /></I18nProvider>);
    expect(await screen.findByRole("heading", { level: 1, name: "Paramètres" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Fournisseur Usenet" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Client de téléchargement" })).toBeInTheDocument();
    expect(screen.getByText("••••• configuré")).toBeInTheDocument();
    expect(screen.getByText(/« 502 too many connections »/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Effacer le mot de passe" })).toBeInTheDocument();
  });

  it("shows the French connection diagnostic after a test", async () => {
    endpoints.testUsenet.mockResolvedValue({ ok: false, diagnostic_code: "auth_failed", message: "x" });
    const user = userEvent.setup();
    render(<I18nProvider><SettingsPage /></I18nProvider>);
    await user.click(await screen.findByRole("button", { name: "Tester la connexion" }));
    expect(await screen.findByText("Authentification refusée : vérifiez l’utilisateur et le mot de passe.")).toBeInTheDocument();
  });

  it("renders the login page and the about dialog in French", async () => {
    endpoints.getAbout.mockResolvedValue({ version: "v1.4.0", nzb_monkey_go_version: "v0.5.0" });
    render(<I18nProvider><AuthProvider><LoginForm /><AboutDialog open onOpenChange={() => {}} /></AuthProvider></I18nProvider>);
    expect(screen.getByLabelText(/Identifiant/, { selector: "input" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Se connecter", hidden: true })).toBeInTheDocument();
    expect(screen.getByAltText("Logo Monkarr")).toBeInTheDocument();
    expect(await screen.findByText("Version")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Fermer" })).toBeInTheDocument();
    expect(screen.getByText(/Recherche Usenet directe à partir d’une capture/)).toBeInTheDocument();
  });

  it("renders the source code row of the about dialog in French", async () => {
    endpoints.getAbout.mockResolvedValue({ version: "v1.4.0", nzb_monkey_go_version: "v0.5.0" });
    render(<I18nProvider><AboutDialog open onOpenChange={() => {}} /></I18nProvider>);
    expect(await screen.findByText("Code source")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /^github\.com\/nyxko-dev\/monkarr ?\(s’ouvre dans un nouvel onglet\)$/, hidden: true })).toBeInTheDocument();
  });

  it("names the new tab of the nzb-monkey-go link in French", async () => {
    endpoints.getAbout.mockResolvedValue({ version: "v1.4.0", nzb_monkey_go_version: "v0.5.0" });
    render(<I18nProvider><AboutDialog open onOpenChange={() => {}} /></I18nProvider>);
    expect(await screen.findByRole("link", { name: /^v0\.5\.0 ?\(s’ouvre dans un nouvel onglet\)$/, hidden: true })).toHaveAttribute(
      "href",
      "https://github.com/Tensai75/nzb-monkey-go",
    );
  });
});

describe("French messages of the helpers", () => {
  it("maps an API error code to French", () => {
    expect(plain(describeApiError(new ApiError(401, "invalid_credentials", "x"), fr))).toBe("Identifiant ou mot de passe incorrect.");
  });

  it("falls back to the French HTTP status message, then to the generic one", () => {
    expect(plain(describeApiError(new ApiError(502, "http_502", "x"), fr))).toBe("Le serveur est injoignable (passerelle).");
    expect(plain(describeApiError(new ApiError(418, "teapot", "x"), fr))).toBe("Une erreur est survenue (code : teapot).");
  });

  it("writes the Retry-After wait in French", () => {
    const error = new ApiError(429, "too_many_attempts", "x", { retryAfterSeconds: 600 });
    expect(plain(describeApiError(error, fr))).toBe("Trop de tentatives échouées. Réessayez dans 10 minutes.");
    expect(plain(formatWait(1, fr))).toBe("1 seconde");
    expect(formatWait(30, translatorFor("en"))).toBe("30 seconds");
  });

  it("describes validation details in French", () => {
    const error = new ApiError(422, "validation_error", "x", {
      details: [{ loc: ["body", "post_date"], msg: "Field required", type: "missing" }],
    });
    expect(describeValidationDetails(error, fr).map(plain)).toEqual(["Date du post : obligatoire."]);
  });

  it("gives a French message to every client-side issue and diagnostic", () => {
    expect(plain(issueMessage("invalid_date", fr))).toBe("Date invalide : utilisez JJ.MM.AAAA (par exemple 05.12.2025).");
    expect(plain(describeDiagnostic("ok", fr))).toBe("Connexion réussie.");
  });
});

describe("number formatting", () => {
  it("formats the pasted-text limit with the language's separators", async () => {
    const user = userEvent.setup();
    render(<I18nProvider><GrabPage /></I18nProvider>);
    const box = screen.getByLabelText(/Ou collez/);
    await user.click(box);
    await user.paste("a".repeat(20_001));
    expect(screen.getByText(/Texte trop long : 20\s000 caractères maximum\./)).toBeInTheDocument();
  });

  it("uses a comma separator in English", async () => {
    window.localStorage.clear();
    const user = userEvent.setup();
    render(<I18nProvider><GrabPage /></I18nProvider>);
    await user.click(screen.getByLabelText(/Or paste/));
    await user.paste("a".repeat(20_001));
    expect(screen.getByText("Text too long: 20,000 characters maximum.")).toBeInTheDocument();
  });
});
