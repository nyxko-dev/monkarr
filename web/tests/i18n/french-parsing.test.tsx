import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { SettingsPage } from "@/components/settings/settings-page";
import { ApiError } from "@/lib/api/client";
import type { ParsedFields, PublicSettings } from "@/lib/api/types";
import { I18nProvider } from "@/lib/i18n/provider";
import { LOCALE_STORAGE_KEY } from "@/lib/i18n/translate";
import { DEFAULT_LABELS } from "@/lib/settings/parsing";

const endpoints = vi.hoisted(() => ({ getSettings: vi.fn(), updateSettings: vi.fn(), previewParsing: vi.fn() }));
vi.mock("@/lib/api/endpoints", () => endpoints);

const SETTINGS: PublicSettings = {
  usenet: { host: "news.example.invalid", port: 563, ssl: true, username: "user", password: { configured: true }, connections: 4 },
  nzbget: { host: "nzbget", port: 6789, ssl: false, username: null, password: { configured: false }, api_profile: "auto" },
  download_client: { active: "nzbget" },
  sabnzbd: { host: "sabnzbd", port: 8080, ssl: false, url_base: "", api_key: { configured: false }, api_profile: "auto" },
  categories: { sonarr_category: "tv", radarr_category: "movies", rules: [] },
  search_window: { timestamp_hours_back: 1, timestamp_hours_forward: 1, day_hours_back: 6, day_hours_forward: 6, overview_timeout: 15, overview_retries: 3, post_time_utc: false },
  indexer: { api_key_configured: false, public_url: null, rss_cache_seconds: 300 },
  queue: { history_days: 30 }, byparr: { url: null, timeout_seconds: 60 },
  labels: DEFAULT_LABELS,
  exclusions: { entries: [] },
};

const PARSED: ParsedFields = {
  subject: null,
  title: "T-FICTIF.WEB",
  groups: [],
  poster: null,
  post_age: null,
  post_date: null,
  post_timestamp: null,
  post_time: null,
  category_label: null,
  category_target: null,
  languages: null,
  source: "labels",
  warnings: ["field_emptied_by_exclusions"],
  emptied_fields: ["subject"],
};

beforeEach(() => {
  Object.values(endpoints).forEach((m) => m.mockReset());
  window.localStorage.clear();
  window.localStorage.setItem(LOCALE_STORAGE_KEY, "fr");
  endpoints.getSettings.mockResolvedValue(SETTINGS);
  endpoints.updateSettings.mockResolvedValue(SETTINGS);
  endpoints.previewParsing.mockResolvedValue({ fields: PARSED, ocr_text: null });
});

async function openTab() {
  const user = userEvent.setup();
  render(
    <I18nProvider>
      <SettingsPage />
    </I18nProvider>,
  );
  await user.click(await screen.findByRole("tab", { name: "Analyse" }));
  return user;
}

describe("French rendering of the Parsing tab", () => {
  it("names the tab Analyse and its sections in French", async () => {
    await openTab();
    expect(screen.getByRole("heading", { name: "Libellés du forum" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Libellés ignorés" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Liste d’exclusions" })).toBeInTheDocument();
    expect(screen.getByRole("group", { name: "Essai sur un texte" })).toBeInTheDocument();
  });

  it("translates the field names, the required mark and the buttons", async () => {
    await openTab();
    expect(screen.getByRole("group", { name: /^Sujet \(nom à chercher\).*obligatoire/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Ajouter un libellé à Posteur" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Rétablir les libellés du forum par défaut" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Ajouter une exclusion" })).toBeInTheDocument();
  });

  it("translates the move buttons and the priority hint of the labels", async () => {
    await openTab();
    const release = screen.getByRole("group", { name: /^Nom de la release/ });
    expect(within(release).getByRole("button", { name: "Descendre le libellé 1 de Nom de la release" })).toHaveAttribute(
      "title",
      "Descendre le libellé 1 de Nom de la release",
    );
    expect(within(release).getByRole("button", { name: "Monter le libellé 2 de Nom de la release" })).toBeInTheDocument();
    expect(within(release).getByText("Quand plusieurs libellés sont dans le texte, le plus haut l’emporte.")).toBeInTheDocument();
  });

  it("keeps the forum labels as they appear on the forum", async () => {
    await openTab();
    expect(screen.getByRole("textbox", { name: "Sujet (nom à chercher) : libellé 1" })).toHaveValue("Nom à chercher dans les groupes");
  });

  it("translates the client validation messages", async () => {
    const user = await openTab();
    await user.click(screen.getByRole("button", { name: "Ajouter un libellé à Posteur" }));
    await user.click(screen.getByRole("button", { name: "Enregistrer" }));
    expect(await screen.findByText("Ce champ est obligatoire.")).toBeInTheDocument();
  });

  it("translates the server refusals", async () => {
    endpoints.updateSettings.mockRejectedValue(
      new ApiError(422, "validation_error", "The request is invalid", {
        details: [{ loc: ["body", "labels", "fields", "poster", 1], type: "labels_duplicate", msg: "x" }],
      }),
    );
    const user = await openTab();
    await user.click(screen.getByRole("button", { name: "Ajouter une exclusion" }));
    await user.click(screen.getByRole("textbox", { name: "Exclusion 1" }));
    await user.paste("[PUB]");
    await user.click(screen.getByRole("button", { name: "Enregistrer" }));
    expect(await screen.findByText("Posteur : déjà utilisé par un autre champ ou libellé ignoré.")).toBeInTheDocument();
  });

  it("translates the result of the test, its warnings and the emptied fields", async () => {
    const user = await openTab();
    const box = screen.getByRole("group", { name: "Essai sur un texte" });
    await user.click(within(box).getByLabelText("Texte à essayer"));
    await user.paste("Release : T-FICTIF.WEB");
    await user.click(within(box).getByRole("button", { name: "Essayer le texte" }));
    const table = await screen.findByRole("table", { name: "Champs trouvés" });
    expect(within(table).getByRole("row", { name: /^Sujet/ })).toHaveTextContent("(vide)");
    expect(screen.getByText(/Les exclusions ont retiré toute la valeur d’un champ/)).toBeInTheDocument();
    expect(screen.getByText("Vidés par les exclusions : Sujet.")).toBeInTheDocument();
    await waitFor(() => expect(endpoints.updateSettings).not.toHaveBeenCalled());
  });

  it("confirms a save in French", async () => {
    const user = await openTab();
    await user.click(screen.getByRole("button", { name: "Ajouter une exclusion" }));
    await user.click(screen.getByRole("textbox", { name: "Exclusion 1" }));
    await user.paste("[PUB]");
    await user.click(screen.getByRole("button", { name: "Enregistrer" }));
    expect(await screen.findByText("Paramètres d’analyse enregistrés.")).toBeInTheDocument();
  });
});
