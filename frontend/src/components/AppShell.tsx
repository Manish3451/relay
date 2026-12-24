// The app's frame: the left rail (grouped like the mock-ups), the top bar with breadcrumbs, and the
// outbound "pretend phone" banner that rings when the scheduler calls a browser line.
import { useEffect, useState, type FormEvent } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router";

import { useAuth } from "../lib/auth";
import { CrumbProvider, useCrumbLabel } from "../lib/crumb";
import { useOrg } from "../lib/org";
import { Ringer } from "./Ringer";

const RAIL: [string, [string, string][]][] = [
  ["Build", [["/app/agents", "Agents"], ["/app/knowledge", "Knowledge"], ["/app/numbers", "Phone numbers"]]],
  ["Run", [
    ["/app/live", "Live calls"], ["/app/calls", "Calls"], ["/app/scheduled", "Scheduled calls"],
    ["/app/campaigns", "Campaigns"], ["/app/bookings", "Bookings"], ["/app/contacts", "Contacts"],
  ]],
  ["Measure", [["/app/analytics", "Analytics"], ["/app/evals", "Evaluations"]]],
  ["Set up", [["/app/calendar", "Calendar"], ["/app/integrations", "Integrations"], ["/app/settings", "Settings"]]],
];

const TITLES: Record<string, string> = Object.fromEntries(RAIL.flatMap(([, items]) => items));

export function AppShell() {
  const [menu, setMenu] = useState(false);
  const location = useLocation();
  useEffect(() => setMenu(false), [location.pathname]);

  return (
    <CrumbProvider>
    <div className="app">
      <Rail open={menu} />
      <div className="main">
        <TopBar onMenu={() => setMenu((m) => !m)} menuOpen={menu} />
        <Ringer />
        <main className="content" id="main">
          <Outlet />
        </main>
      </div>
    </div>
    </CrumbProvider>
  );
}

function Rail({ open }: { open: boolean }) {
  const { me, org, role, switchOrg } = useOrg();
  const { isDev, email, signOut } = useAuth();
  const navigate = useNavigate();
  const orgs = me?.memberships ?? [];

  return (
    <aside className={open ? "rail rail--open" : "rail"} aria-label="App" id="rail">
      <div className="org">
        <Link className="wordmark" to="/app/agents">
          Relay
        </Link>
        {org ? <span className="tag" title={org.name}>{shortName(org.name)}</span> : null}
      </div>
      {orgs.length > 1 ? (
        <div className="field">
          <label htmlFor="org-switch">Organisation</label>
          <select id="org-switch" className="input" value={org?.id ?? ""} onChange={(e) => switchOrg(e.target.value)}>
            {orgs.map((m) => (
              <option key={m.org.id} value={m.org.id}>
                {m.org.name}
              </option>
            ))}
          </select>
        </div>
      ) : null}
      {RAIL.map(([group, items]) => (
        <div className="group" key={group}>
          <h5>{group}</h5>
          {items.map(([to, label]) => (
            <NavLink key={to} to={to}>
              <span>{label}</span>
            </NavLink>
          ))}
        </div>
      ))}
      <span className="grow" />
      <div className="me">
        {me ? (
          <>
            {me.user.name || me.user.email || email}
            {role ? `, ${role}` : ""}
            <br />
            {org?.name}
          </>
        ) : null}
        {isDev ? (
          <p className="hint" style={{ marginTop: 6 }}>Dev auth: no login on this server.</p>
        ) : (
          <button
            type="button"
            className="linkbtn"
            onClick={async () => {
              await signOut();
              navigate("/login");
            }}
          >
            Log out
          </button>
        )}
      </div>
    </aside>
  );
}

function TopBar({ onMenu, menuOpen }: { onMenu: () => void; menuOpen: boolean }) {
  const location = useLocation();
  const navigate = useNavigate();
  const [q, setQ] = useState("");
  const base = "/" + location.pathname.split("/").slice(1, 3).join("/");
  const title = TITLES[base] ?? (base === "/app/onboarding" ? "Set up" : "");
  const deeper = location.pathname !== base;
  const detail = useCrumbLabel();

  const search = (e: FormEvent) => {
    e.preventDefault();
    if (q.trim()) navigate(`/app/calls?q=${encodeURIComponent(q.trim())}`);
  };

  return (
    <header className="topbar">
      <button type="button" className="btn btn--card btn--sm mob" onClick={onMenu} aria-expanded={menuOpen} aria-controls="rail">
        Menu
      </button>
      <nav className="crumbs" aria-label="Breadcrumb">
        {deeper ? <Link to={base}>{title}</Link> : title}
        {deeper && detail ? ` / ${detail}` : null}
      </nav>
      <span className="grow" />
      <form role="search" onSubmit={search}>
        <label className="visually-hidden" htmlFor="q">Search calls</label>
        <input id="q" className="input search" placeholder="Search calls by name or number" value={q} onChange={(e) => setQ(e.target.value)} />
      </form>
      <Link className="btn btn--card btn--sm" to="/app/agents?test=1">
        Test call
      </Link>
    </header>
  );
}

function shortName(name: string): string {
  return name.length > 14 ? `${name.slice(0, 13)}…` : name;
}
