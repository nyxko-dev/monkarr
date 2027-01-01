/**
 * API profiles of the download clients (ADR 0024), mirror of api/app/client_profiles.py: one
 * profile per API Monkarr knows, covering one major version or a range of consecutive major
 * versions (`firstMajor` to `lastMajor`), with the versions that were tested.
 * `auto` follows the version the client reports; a profile id forces that API.
 */
import type { ApiProfileChoice, ClientKind, ProfileId, VersionStatus } from "@/lib/api/types";

export interface ApiProfileInfo {
  id: ProfileId;
  kind: ClientKind;
  product: string;
  firstMajor: number;
  /** Absent: the profile covers `firstMajor` only. */
  lastMajor?: number;
  tested: readonly string[];
}

export const API_PROFILES: readonly ApiProfileInfo[] = [
  { id: "nzbget-26", kind: "nzbget", product: "NZBGet", firstMajor: 26, tested: ["26.3"] },
  { id: "sabnzbd-5", kind: "sabnzbd", product: "SABnzbd", firstMajor: 5, tested: ["5.2.1"] },
];

/** `NZBGet 26.x` for one major version, `NZBGet 24.x–26.x` for a range (same as the server). */
export function rangeLabel(profile: ApiProfileInfo): string {
  if (profile.lastMajor === undefined) return `${profile.product} ${profile.firstMajor}.x`;
  return `${profile.product} ${profile.firstMajor}.x–${profile.lastMajor}.x`;
}

export const AUTO_PROFILE = "auto";

export function profilesOf(kind: ClientKind): ApiProfileInfo[] {
  return API_PROFILES.filter((profile) => profile.kind === kind);
}

export function profileLabel(id: ProfileId): string {
  const profile = API_PROFILES.find((candidate) => candidate.id === id);
  return profile ? rangeLabel(profile) : id;
}

/** A value of the select that is an allowed choice for this client. */
export function isProfileChoice(kind: ClientKind, value: string): value is ApiProfileChoice {
  return value === AUTO_PROFILE || profilesOf(kind).some((profile) => profile.id === value);
}

/** Statuses the test result warns about (same set as the server's `WARNING_STATUSES`). */
export function isVersionWarning(status: VersionStatus): boolean {
  return status === "untested" || status === "unknown_major" || status === "undetected" || status === "forced_mismatch";
}
