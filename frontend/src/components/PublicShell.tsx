// The public site's frame: the dark slab nav on top, the index-column footer below.
import { Link, NavLink, Outlet } from "react-router";

import { useAuth } from "../lib/auth";

const NAV: [string, string][] = [
  ["/features", "Product"],
  ["/use-cases", "Use cases"],
  ["/pricing", "Pricing"],
  ["/docs", "Docs"],
];

export function PublicShell() {
  const { signedIn, isDev } = useAuth();
  return (
    <>
      <header className="slab">
        <div className="container">
          <Link className="wordmark" to="/">
            Relay
          </Link>
          <nav aria-label="Main">
            {NAV.map(([to, label]) => (
              <NavLink key={to} to={to}>
                {label}
              </NavLink>
            ))}
          </nav>
          <span className="grow" />
          {signedIn && !isDev ? null : (
            <Link className="signin" to="/login">
              Log in
            </Link>
          )}
          <Link className="btn btn--card" to={signedIn ? "/app" : "/signup"}>
            {signedIn ? "Open the app" : "Start free"}
          </Link>
        </div>
      </header>
      <main>
        <Outlet />
      </main>
      <Footer />
    </>
  );
}

function Footer() {
  return (
    <footer className="foot">
      <div className="container">
        <div className="cols">
          <div>
            <Link className="wordmark" to="/">
              Relay
            </Link>
            <p className="small muted" style={{ marginTop: 8, maxWidth: "30ch" }}>
              Phone agents that answer, book, call back and hand over. Built as an engineering case study.
            </p>
          </div>
          <div>
            <h2>Product</h2>
            <ul>
              <li><Link to="/features">How it works</Link></li>
              <li><Link to="/use-cases">Use cases</Link></li>
              <li><Link to="/pricing">Pricing</Link></li>
            </ul>
          </div>
          <div>
            <h2>Build</h2>
            <ul>
              <li><Link to="/docs">API overview</Link></li>
              <li><Link to="/docs#webhooks">Webhooks</Link></li>
              <li><a href="/api/docs">OpenAPI reference</a></li>
            </ul>
          </div>
          <div>
            <h2>Account</h2>
            <ul>
              <li><Link to="/signup">Sign up</Link></li>
              <li><Link to="/login">Log in</Link></li>
              <li><Link to="/forgot">Reset password</Link></li>
            </ul>
          </div>
          <div>
            <h2>App</h2>
            <ul>
              <li><Link to="/app/agents">Agents</Link></li>
              <li><Link to="/app/calls">Calls</Link></li>
              <li><Link to="/app/evals">Evaluations</Link></li>
            </ul>
          </div>
        </div>
        <p className="legal">Relay is a working name. No customers, logos or results are shown because none exist yet.</p>
      </div>
    </footer>
  );
}
