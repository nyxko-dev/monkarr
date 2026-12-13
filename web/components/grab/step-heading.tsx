import { cn } from "@/lib/utils";

/**
 * Numbered heading of a part of the new download page: a round step badge, the `h2`
 * (target of the section's `aria-labelledby`) and a short intro. The number is decorative:
 * the order is already given by the document.
 */
export function StepHeading({
  id,
  step,
  title,
  intro,
  emphasis = false,
}: {
  id: string;
  step: number;
  title: string;
  intro: string;
  /** Filled badge for the part that ends in the action (the post details). */
  emphasis?: boolean;
}) {
  return (
    <div className="flex items-start gap-3">
      <span
        aria-hidden="true"
        data-testid="step-badge"
        className={cn(
          "flex size-7 shrink-0 items-center justify-center rounded-full text-sm font-semibold",
          emphasis ? "bg-primary text-primary-foreground" : "border border-primary text-primary",
        )}
      >
        {step}
      </span>
      <div className="flex flex-col gap-1">
        <h2 id={id} className="text-lg leading-7 font-semibold">
          {title}
        </h2>
        <p className="text-sm text-muted-foreground">{intro}</p>
      </div>
    </div>
  );
}
