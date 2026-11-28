import { Activity, BookCheck, ClipboardCheck, FileSearch, FileText, FolderKanban, Gauge, LayoutDashboard,
         ListChecks, PlayCircle, ScrollText, Settings, ShieldQuestion, type LucideIcon } from "lucide-react";

// The 13 workspaces, in the specified order.
export const NAV: { href: string; label: string; icon: LucideIcon }[] = [
  { href: "/overview", label: "Overview", icon: LayoutDashboard },
  { href: "/cases", label: "Credit cases", icon: FolderKanban },
  { href: "/documents", label: "Documents", icon: FileSearch },
  { href: "/underwriting", label: "Underwriting", icon: PlayCircle },
  { href: "/execution", label: "Agent execution", icon: Activity },
  { href: "/financials", label: "Financial analysis", icon: Gauge },
  { href: "/stress", label: "Stress testing", icon: ListChecks },
  { href: "/review", label: "Human review", icon: ClipboardCheck },
  { href: "/reports", label: "Reports", icon: FileText },
  { href: "/evidence", label: "Execution evidence", icon: BookCheck },
  { href: "/validation", label: "Independent validation", icon: ShieldQuestion },
  { href: "/audit", label: "Audit trail", icon: ScrollText },
  { href: "/settings", label: "Settings", icon: Settings },
];
