const icon = (name: string) => (p: any) => <svg data-icon={name} width="16" height="16" aria-hidden className={p.className} />;
export const Activity = icon("activity"), Ban = icon("ban"), BookCheck = icon("book-check"), ClipboardCheck = icon("clipboard-check"),
  Download = icon("download"), FileSearch = icon("file-search"), FileText = icon("file-text"), FolderKanban = icon("folder-kanban"),
  Gauge = icon("gauge"), LayoutDashboard = icon("layout-dashboard"), ListChecks = icon("list-checks"), LogOut = icon("log-out"),
  Play = icon("play"), PlayCircle = icon("play-circle"), RotateCcw = icon("rotate-ccw"), ScrollText = icon("scroll-text"),
  Search = icon("search"), Settings = icon("settings"), ShieldHalf = icon("shield-half"), ShieldQuestion = icon("shield-question"),
  Upload = icon("upload");
