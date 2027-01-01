/**
 * Application version shown on the login page (ADR 0009): the `package.json` version inlined at
 * build time, "dev" for the placeholder `0.0.0-dev`, a missing value or anything that does not
 * look like a tag (same rule as the server's `read_project_info`).
 */
export const DEV_PLACEHOLDER = "0.0.0-dev";
export const DEV_VERSION = "dev";
const TAG = /^[0-9A-Za-z][0-9A-Za-z._+-]{0,63}$/;

export function displayVersion(raw: string | undefined): string {
  if (raw === undefined || raw === DEV_PLACEHOLDER || !TAG.test(raw)) return DEV_VERSION;
  return raw;
}

export const APP_VERSION = displayVersion(process.env.NEXT_PUBLIC_MONKARR_VERSION);
