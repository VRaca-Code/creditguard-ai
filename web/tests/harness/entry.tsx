// Harness entry: the real Shell, providers and page components, routed by the URL hash.
import { createRoot } from "react-dom/client";
import { useSyncExternalStore } from "react";
import { Providers } from "@/app/providers";
import { Shell } from "@/components/shell/shell";
import SignIn from "@/app/sign-in/page";
import Overview from "@/app/(workspace)/overview/page";
import Cases from "@/app/(workspace)/cases/page";
import Documents from "@/app/(workspace)/documents/page";
import Underwriting from "@/app/(workspace)/underwriting/page";
import Execution from "@/app/(workspace)/execution/page";
import Financials from "@/app/(workspace)/financials/page";
import Stress from "@/app/(workspace)/stress/page";
import Review from "@/app/(workspace)/review/page";
import Reports from "@/app/(workspace)/reports/page";
import ReportDetail from "@/app/(workspace)/reports/[id]/page";
import Evidence from "@/app/(workspace)/evidence/page";
import Validation from "@/app/(workspace)/validation/page";
import Audit from "@/app/(workspace)/audit/page";
import Settings from "@/app/(workspace)/settings/page";

const PAGES: Record<string, () => any> = { overview: Overview, cases: Cases, documents: Documents, underwriting: Underwriting,
  execution: Execution, financials: Financials, stress: Stress, review: Review, reports: Reports, evidence: Evidence,
  validation: Validation, audit: Audit, settings: Settings };
const sub = (cb: () => void) => { addEventListener("hashchange", cb); return () => removeEventListener("hashchange", cb); };
const path = () => (location.hash.slice(1) || "/overview").split("?")[0];

function App() {
  const p = useSyncExternalStore(sub, path, path);
  if (p === "/sign-in") return <SignIn />;
  const [, first, second] = p.split("/");
  const Page = first === "reports" && second ? ReportDetail : PAGES[first] ?? Overview;
  return <Shell><Page /></Shell>;
}
createRoot(document.getElementById("root")!).render(<Providers><App /></Providers>);
