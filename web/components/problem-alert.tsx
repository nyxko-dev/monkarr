"use client";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { describeProblem } from "@/lib/api/errors";
import { useI18n } from "@/lib/i18n/provider";

/** Destructive alert for a failed request: headline from the error code, then validation details. */
export function ProblemAlert({ error }: { error: unknown }) {
  const i18n = useI18n();
  const problem = describeProblem(error, i18n);
  return (
    <Alert variant="destructive" role="alert">
      <AlertDescription>
        <p className="font-semibold">{problem.message}</p>
        {problem.details.length > 0 ? (
          <ul className="mt-1 list-disc pl-5">
            {problem.details.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        ) : null}
      </AlertDescription>
    </Alert>
  );
}
