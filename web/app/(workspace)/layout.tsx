import { Suspense } from "react";
import { Shell } from "@/components/shell/shell";

export default function WorkspaceLayout({ children }: { children: React.ReactNode }) {
  return <Shell><Suspense fallback={<p className="text-ink-2">Loading</p>}>{children}</Suspense></Shell>;
}
