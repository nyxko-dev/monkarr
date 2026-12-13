/** Feed fetch outcomes (`last_status.error_code`, `FeedTestResult.error_code`) in the active language. */
import { ENGLISH, type Translator } from "@/lib/i18n/translate";

/**
 * Text of a failed fetch: the dictionary text of its code, else the server's fixed English message,
 * else a generic line carrying the code.
 */
export function describeFeedFailure(
  code: string | null,
  message: string | null,
  i18n: Translator = ENGLISH,
): string {
  const known = code === null ? undefined : i18n.lookup(`feeds.failure.${code}`);
  if (known !== undefined) return known;
  if (message) return message;
  return code === null ? i18n.t("feeds.failure.unknown") : i18n.t("error.generic", { code });
}
