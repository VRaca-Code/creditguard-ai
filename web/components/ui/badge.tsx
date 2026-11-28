import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const badgeVariants = cva("inline-flex items-center gap-1 rounded px-2 py-0.5 text-xs font-semibold whitespace-nowrap", {
  variants: {
    tone: {
      neutral: "bg-ground text-ink-2 border border-rule",
      notPerformed: "border border-dashed border-ink-3 text-ink-2 bg-sheet",
      verified: "bg-verified-bg text-verified",
      warn: "bg-warn-bg text-warn",
      bad: "bg-bad-bg text-bad",
      action: "bg-action/10 text-action",
    },
  },
  defaultVariants: { tone: "neutral" },
});

export function Badge({ className, tone, ...p }: React.HTMLAttributes<HTMLSpanElement> & VariantProps<typeof badgeVariants>) {
  return <span className={cn(badgeVariants({ tone }), className)} {...p} />;
}
