"use client";

import { Field } from "@/components/field";
import { NativeSelect } from "@/components/ui/native-select";
import type { ApiProfileChoice, ClientKind, ConnectionTestResult } from "@/lib/api/types";
import { useI18n } from "@/lib/i18n/provider";
import { AUTO_PROFILE, isProfileChoice, isVersionWarning, profileLabel, profilesOf, rangeLabel } from "@/lib/settings/client-profiles";

interface ClientProfileFieldProps {
  kind: ClientKind;
  value: ApiProfileChoice;
  onChange(value: ApiProfileChoice): void;
}

/** "Client version" select (ADR 0024): automatic, or one API profile per major version. */
export function ClientProfileField({ kind, value, onChange }: ClientProfileFieldProps) {
  const { t } = useI18n();
  return (
    <Field id={`${kind}-api-profile`} label={t("clientProfile.label")} hint={t("clientProfile.hint")} className="max-w-80">
      {(props) => (
        <NativeSelect
          {...props}
          name={`${kind}-api-profile`}
          value={value}
          onChange={(e) => {
            if (isProfileChoice(kind, e.target.value)) onChange(e.target.value);
          }}
        >
          <option value={AUTO_PROFILE}>{t("clientProfile.auto")}</option>
          {profilesOf(kind).map((profile) => (
            <option key={profile.id} value={profile.id}>
              {t("clientProfile.option", { label: rangeLabel(profile), tested: profile.tested.join(", ") })}
            </option>
          ))}
        </NativeSelect>
      )}
    </Field>
  );
}

/** The API profile line of a successful test, and a warning when the version was not tested
 * (a failed test already says why: its unread version is not repeated). */
export function ClientProfileResult({ result }: { result: ConnectionTestResult }) {
  const { t } = useI18n();
  const status = result.version_status;
  if (!result.ok || !result.api_profile || !status) return null;
  const profile = profileLabel(result.api_profile);
  const version = result.version ?? "";
  return (
    <div data-profile-status={status}>
      <p>{t("clientProfile.used", { profile })}</p>
      {isVersionWarning(status) ? (
        <p className="font-semibold" data-profile-warning="">
          {t(`clientProfile.status.${status}`, { profile, version })}
        </p>
      ) : null}
    </div>
  );
}
