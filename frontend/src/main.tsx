import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { api, ApiError, AppConfig, DemoUser, setToken, signOut } from "./api";
import { ExecutionBadge, ModeBadge } from "./components/bits";
import { resetIdentity, useMe } from "./config";
import { Documents, Execution, Financials, Stress } from "./pages/Analysis";
import { ValidationPage } from "./pages/Validation";
import { EvidencePage } from "./pages/Evidence";
import { Audit, Cases, Evaluations, Overview, ReviewQueue, Settings } from "./pages/Workspaces";
import { FaultDemo } from "./pages/FaultDemo";
import { NewAssessment } from "./pages/NewAssessment";
import { ReportPage } from "./pages/ReportPage";
import { Reports } from "./pages/Reports";

function useHash() {
  const [hash, setHash] = useState(window.location.hash || "#/");
  useEffect(() => {
    const on = () => {
      setHash(window.location.hash || "#/");
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return [hash, (h: string) => { window.location.hash = h; }] as const;
}

function SignIn({ onDone, mode }: { onDone: () => void; mode?: string }) {
  const [t, setT] = useState("");
  const [users, setUsers] = useState<DemoUser[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { api.demoUsers().then(setUsers).catch(() => setUsers(null)); }, []);
  const asUser = async (sub: string) => {
    try { setToken((await api.demoToken(sub)).access_token); window.location.hash = "#/overview"; window.location.reload(); } catch (e: any) { setErr(e.message); }
  };
  return (
    <section className="signin">
      <h1>Sign in to CreditGuard AI</h1>
      {users ? (
        <>
          <p className="lede">Local demonstration identity provider. Each user is synthetic and receives a signed token with their
            organisation and role; the server checks every permission. A real deployment signs in through its OIDC provider instead.</p>
          <div className="user-grid">
            {users.map((u) => (
              <button key={u.sub} className="user" onClick={() => asUser(u.sub)}>
                <strong>{u.name}</strong>
                <span>{u.roles.map((r) => r.replace(/_/g, " ")).join(", ")}</span>
                <span className="sub">{u.org}</span>
              </button>
            ))}
          </div>
        </>
      ) : mode === "oidc" ? (
        <p>Sign in through your organisation's identity provider, then paste the access token it issues.</p>
      ) : (
        <p>This CreditGuard instance needs its API token.</p>
      )}
      {!users && (
        <>
          <div className="field">
            <label htmlFor="tok">{mode === "oidc" ? "Access token" : "API token"}</label>
            <input id="tok" type="password" value={t} onChange={(e) => setT(e.target.value)} />
          </div>
          <button className="button primary" disabled={!t} onClick={() => { setToken(t); window.location.reload(); }}>Sign in</button>
        </>
      )}
      {err && <p className="error">{err}</p>}
    </section>
  );
}

const NAV: [string, string, string][] = [
  ["/overview", "Overview", "M3 13h8V3H3zm10 8h8V11h-8zM3 21h8v-6H3zm10-18v6h8V3z"],
  ["/cases", "Credit cases", "M4 6h16M4 12h16M4 18h10"],
  ["/documents", "Documents", "M6 2h9l5 5v15H6zM14 2v6h6"],
  ["/underwriting", "Underwriting", "M12 5v14M5 12h14"],
  ["/execution", "Agent execution", "M5 5h4v4H5zM15 5h4v4h-4zM10 15h4v4h-4zM7 9v3h10V9M12 12v3"],
  ["/financials", "Financial analysis", "M4 20V10M10 20V4M16 20v-7M22 20H2"],
  ["/stress", "Stress testing", "M3 17l6-6 4 4 8-8"],
  ["/review", "Human review", "M12 12a4 4 0 100-8 4 4 0 000 8zM4 21c0-4 4-6 8-6s8 2 8 6"],
  ["/reports", "Reports", "M7 3h10v18H7zM10 8h4M10 12h4"],
  ["/evidence", "Execution evidence", "M4 4h16v16H4zM8 9h8M8 13h8M8 17h5"],
  ["/validation", "Independent validation", "M12 2l8 4v6c0 5-3.5 8.5-8 10-4.5-1.5-8-5-8-10V6z"],
  ["/audit", "Audit trail", "M12 8v4l3 2M12 3a9 9 0 110 18 9 9 0 010-18"],
  ["/settings", "Settings", "M12 15a3 3 0 100-6 3 3 0 000 6zM19 12l2-1-2-4-2 1-2-1V5h-4v2l-2 1-2-1-2 4 2 1v2l-2 1 2 4 2-1 2 1v2h4v-2l2-1 2 1 2-4-2-1z"],
];

function App() {
  const [hash, go] = useHash();
  const [config, setConfig] = useState<AppConfig | null>(null);
  const [needsAuth, setNeedsAuth] = useState(false);
  const [bootError, setBootError] = useState<string | null>(null);
  const [theme, setTheme] = useState<string>(() => { try { return localStorage.getItem("cg.theme") || "light"; } catch { return "light"; } });
  useEffect(() => { document.documentElement.dataset.theme = theme; try { localStorage.setItem("cg.theme", theme); } catch { /* ignore */ } }, [theme]);

  const boot = () =>
    api.config().then((c) => { setConfig(c); setNeedsAuth(false); }).catch((e) => {
      if (e instanceof ApiError && e.status === 401) setNeedsAuth(true);
      else setBootError(e.message);
    });
  useEffect(() => { boot(); }, []);
  const me = useMe();

  const route = hash.replace(/^#/, "").split("?")[0];
  const reportMatch = route.match(/^\/reports\/(rpt_[a-z0-9]+)$/);
  let page: React.ReactNode;
  if (needsAuth) return <SignIn onDone={boot} mode={config?.auth_mode} />;
  if (bootError) page = <p className="error">CreditGuard is not reachable: {bootError}</p>;
  else if (route === "/underwriting" || route === "/new") page = <NewAssessment go={go} />;
  else if (route === "/demo") page = <FaultDemo config={config} />;
  else if (reportMatch) page = <ReportPage id={reportMatch[1]} go={go} />;
  else if (route === "/reports") page = <Reports />;
  else if (route === "/cases") page = <Cases />;
  else if (route === "/documents") page = <Documents />;
  else if (route === "/execution") page = <Execution config={config} />;
  else if (route === "/validation") page = <ValidationPage />;
  else if (route === "/evidence") page = <EvidencePage />;
  else if (route === "/financials") page = <Financials />;
  else if (route === "/stress") page = <Stress />;
  else if (route === "/review") page = <ReviewQueue />;
  else if (route === "/evaluations") page = <Evaluations />;
  else if (route === "/audit") page = <Audit />;
  else if (route === "/settings") page = <Settings config={config} me={me} />;
  else page = <Overview config={config} />;

  const active = (p: string) => route === p || (p === "/reports" && !!reportMatch) || (p === "/overview" && (route === "/" || route === ""));
  return (
    <div className="shell">
      <aside className="sidebar">
        <a href="#/overview" className="brand">
          <svg width="26" height="26" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 2l8 4v6c0 5-3.5 8.5-8 10-4.5-1.5-8-5-8-10V6z" fill="none" stroke="currentColor" strokeWidth="1.8" /><path d="M8.5 15.5v-3M12 15.5v-6M15.5 15.5v-4.5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" /></svg>
          <span><strong>CreditGuard AI</strong><small>Intelligent Corporate Credit Underwriting Platform</small></span>
        </a>
        <nav aria-label="Main">
          {NAV.map(([p, label, d]) => (
            <a key={p} href={`#${p}`} aria-current={active(p) ? "page" : undefined}>
              <svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true"><path d={d} fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" /></svg>
              {label}
            </a>
          ))}
          {config?.fault_injection_allowed && config.validator_mode !== "not_performed" && <a href="#/demo" aria-current={route === "/demo" ? "page" : undefined} className="nav-demo">Fault demo (synthetic)</a>}
        </nav>
      </aside>
      <div className="workspace">
        <header className="top">
          <div className="top-meta">
            {config && (
              <>
                <ModeBadge mode={config.validator_mode} />
                <ExecutionBadge mode={config.execution_mode} orchestrator={config.orchestrator} />
                <span className="env" title={`Model: ${config.llm_model}`}>{config.app_env}</span>
              </>
            )}
          </div>
          <div className="top-user">
            <button className="button small" onClick={() => setTheme(theme === "dark" ? "light" : "dark")} aria-label="Switch colour theme">
              {theme === "dark" ? "Light theme" : "Dark theme"}
            </button>
            {me && <span className="who">{me.name}<small>{me.roles.join(", ").replace(/_/g, " ")}, {me.org}</small></span>}
            {config?.auth_mode && config.auth_mode !== "legacy" && (
              <button className="button small" onClick={() => { signOut(); resetIdentity(); window.location.reload(); }}>Sign out</button>
            )}
          </div>
        </header>
        <main>{page}</main>
        <footer className="foot">
          CreditGuard AI drafts non-binding policy observations for a human underwriter. It never approves or rejects a loan.
          {config?.validator_mode !== "real" && " Independent validation has not been performed."} All demonstration data is synthetic.
        </footer>
      </div>
    </div>
  );
}

createRoot(document.getElementById("root")!).render(<App />);
