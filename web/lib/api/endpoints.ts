/** Typed wrappers of the API routes (see docs/architecture.md). */
import { api, setCsrfToken } from "./client";
import type {
  AboutInfo,
  ConnectionTestResult,
  DownloadProgress,
  Feed,
  FeedTestBody,
  FeedTestResult,
  FeedWrite,
  NewApiKey,
  NzbInspection,
  NzbQueueRequestBody,
  ParseResponse,
  ParsingPreviewBody,
  PasswordChangeBody,
  PublicSettings,
  QueueClearResult,
  QueueItem,
  QueueList,
  QueueLogs,
  QueueRequestBody,
  SessionInfo,
  SettingsUpdate,
} from "./types";

function remember(info: SessionInfo): SessionInfo {
  setCsrfToken(info.authenticated ? info.csrf_token : null);
  return info;
}

/** Session state; also hands out (and stores) the CSRF token. Never redirects on its own. */
export async function getSession(signal?: AbortSignal): Promise<SessionInfo> {
  return remember(await api.get<SessionInfo>("/api/auth/session", { signal }));
}

export async function login(username: string, password: string): Promise<SessionInfo> {
  return remember(
    await api.post<SessionInfo>("/api/auth/login", {
      json: { username, password },
      skipUnauthorizedHandler: true,
    }),
  );
}

export async function logout(): Promise<void> {
  try {
    await api.post<void>("/api/auth/logout", { skipUnauthorizedHandler: true });
  } finally {
    setCsrfToken(null);
  }
}

/** Password change rotates the session: the response carries the new CSRF token. */
export async function changePassword(body: PasswordChangeBody): Promise<SessionInfo> {
  return remember(await api.post<SessionInfo>("/api/auth/password", { json: body }));
}

export function parseText(text: string): Promise<ParseResponse> {
  return api.post<ParseResponse>("/api/parse", { json: { text } });
}

export function parseImage(image: Blob, filename = "capture"): Promise<ParseResponse> {
  const form = new FormData();
  form.append("image", image, filename);
  return api.post<ParseResponse>("/api/parse", { body: form });
}

/** Launch a search: creates a queue entry (409 `usenet_not_configured` / `client_not_configured`). */
export function createQueueItem(body: QueueRequestBody): Promise<QueueItem> {
  return api.post<QueueItem>("/api/queue", { json: body });
}

/** Read an NZB file (base64) and get the prefilled fields; nothing is stored (ADR 0018). */
export function inspectNzb(nzb: string, filename: string | null): Promise<NzbInspection> {
  return api.post<NzbInspection>("/api/nzb/inspect", { json: { nzb, filename } });
}

/** Add an NZB file to the queue: sent to the download client without any search (409
 * `client_not_configured`). */
export function createNzbQueueItem(body: NzbQueueRequestBody): Promise<QueueItem> {
  return api.post<QueueItem>("/api/queue/nzb", { json: body });
}

export function getSettings(): Promise<PublicSettings> {
  return api.get<PublicSettings>("/api/settings");
}

export function updateSettings(update: SettingsUpdate): Promise<PublicSettings> {
  return api.put<PublicSettings>("/api/settings", { json: update });
}

/** Try unsaved labels and exclusions on a pasted text; nothing is saved. */
export function previewParsing(body: ParsingPreviewBody): Promise<ParseResponse> {
  return api.post<ParseResponse>("/api/settings/parsing/preview", { json: body });
}

export function testUsenet(): Promise<ConnectionTestResult> {
  return api.post<ConnectionTestResult>("/api/settings/usenet/test");
}

export function testNzbget(): Promise<ConnectionTestResult> {
  return api.post<ConnectionTestResult>("/api/settings/nzbget/test");
}

export function testSabnzbd(): Promise<ConnectionTestResult> {
  return api.post<ConnectionTestResult>("/api/settings/sabnzbd/test");
}

export function testByparr(): Promise<ConnectionTestResult> {
  return api.post<ConnectionTestResult>("/api/settings/byparr/test");
}

/** Application and nzb-monkey-go versions (authenticated). */
export function getAbout(signal?: AbortSignal): Promise<AboutInfo> {
  return api.get<AboutInfo>("/api/about", { signal });
}

/** Generates a new Newznab API key (the previous one stops working); the key is returned once. */
export function regenerateApiKey(): Promise<NewApiKey> {
  return api.post<NewApiKey>("/api/settings/indexer/api-key");
}

// --- RSS feeds and queue (ADR 0012) ---

export function getFeeds(signal?: AbortSignal): Promise<Feed[]> {
  return api.get<Feed[]>("/api/rss/feeds", { signal });
}

export function createFeed(body: FeedWrite): Promise<Feed> {
  return api.post<Feed>("/api/rss/feeds", { json: body });
}

export function updateFeed(id: number, body: Partial<FeedWrite>): Promise<Feed> {
  return api.put<Feed>(`/api/rss/feeds/${id}`, { json: body });
}

/** 409 `feed_busy` while one of the feed's items is being searched or sent. */
export function deleteFeed(id: number): Promise<void> {
  return api.delete<void>(`/api/rss/feeds/${id}`);
}

/** Fetches and parses the feed described by the form; nothing is saved. */
export function testFeed(body: FeedTestBody): Promise<FeedTestResult> {
  return api.post<FeedTestResult>("/api/rss/feeds/test", { json: body });
}

export function getQueue(signal?: AbortSignal): Promise<QueueList> {
  return api.get<QueueList>("/api/queue", { signal });
}

export function retryQueueItem(id: number): Promise<QueueItem> {
  return api.post<QueueItem>(`/api/queue/${id}/retry`);
}

/** Force the download of an NZB NZBGet's duplicate check deleted (ADR 0019): queued again. */
export function redownloadQueueItem(id: number): Promise<QueueItem> {
  return api.post<QueueItem>(`/api/queue/${id}/redownload`);
}

export function cancelQueueItem(id: number): Promise<QueueItem> {
  return api.post<QueueItem>(`/api/queue/${id}/cancel`);
}

export function removeQueueItem(id: number): Promise<void> {
  return api.delete<void>(`/api/queue/${id}`);
}

/** Hides every finished entry of the list (ADR 0014). */
export function clearQueue(): Promise<QueueClearResult> {
  return api.post<QueueClearResult>("/api/queue/clear");
}

/** Live progress of the NZB sent for a queue item, in its download client. */
export function getQueueDownload(id: number, signal?: AbortSignal): Promise<DownloadProgress> {
  return api.get<DownloadProgress>(`/api/queue/${id}/download`, { signal });
}

/** Log lines of an entry after `after` (the `seq` of the last line already shown; 0 for all, `seq` starts at 1). */
export function getQueueLogs(id: number, after: number, signal?: AbortSignal): Promise<QueueLogs> {
  return api.get<QueueLogs>(`/api/queue/${id}/logs?after=${after}`, { signal });
}
