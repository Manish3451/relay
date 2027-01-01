// Every page and how you reach it.
//
//   /, /features, /use-cases, /pricing, /docs        public (no login)
//   /signup, /login, /forgot, /reset-password        accounts (Supabase; skipped in dev auth)
//   /app/...                                          the dashboard: needs a login and an organisation
import { lazy, Suspense, type ComponentType, type ReactNode } from "react";
import { BrowserRouter, Navigate, Outlet, Route, Routes, useLocation } from "react-router";

import { AppShell } from "./components/AppShell";
import { FeedbackProvider } from "./components/feedback";
import { PublicShell } from "./components/PublicShell";
import { ErrorState, Loading } from "./components/ui";
import { AuthProvider, useAuth } from "./lib/auth";
import { OrgProvider, useOrg } from "./lib/org";
import { Forgot, Login, ResetPassword, Signup } from "./pages/auth/AuthPages";
import { Docs } from "./pages/public/Docs";
import { Features } from "./pages/public/Features";
import { Landing } from "./pages/public/Landing";
import { Pricing } from "./pages/public/Pricing";
import { UseCases } from "./pages/public/UseCases";

const page = <T extends Record<string, ComponentType>>(load: () => Promise<T>, name: keyof T) =>
  lazy(async () => ({ default: (await load())[name] as ComponentType }));

const Onboarding = page(() => import("./pages/app/Onboarding"), "Onboarding");
const Agents = page(() => import("./pages/app/Agents"), "Agents");
const AgentBuilder = page(() => import("./pages/app/AgentBuilder"), "AgentBuilder");
const Knowledge = page(() => import("./pages/app/Knowledge"), "Knowledge");
const Numbers = page(() => import("./pages/app/Numbers"), "Numbers");
const Live = page(() => import("./pages/app/Live"), "Live");
const Calls = page(() => import("./pages/app/Calls"), "Calls");
const CallDetail = page(() => import("./pages/app/CallDetail"), "CallDetail");
const Scheduled = page(() => import("./pages/app/Scheduled"), "Scheduled");
const Campaigns = page(() => import("./pages/app/Campaigns"), "Campaigns");
const CampaignBuilder = page(() => import("./pages/app/CampaignBuilder"), "CampaignBuilder");
const Bookings = page(() => import("./pages/app/Bookings"), "Bookings");
const Contacts = page(() => import("./pages/app/Contacts"), "Contacts");
const Calendar = page(() => import("./pages/app/Calendar"), "Calendar");
const Analytics = page(() => import("./pages/app/Analytics"), "Analytics");
const Evals = page(() => import("./pages/app/Evals"), "Evals");
const Integrations = page(() => import("./pages/app/Integrations"), "Integrations");
const Settings = page(() => import("./pages/app/Settings"), "Settings");
const TestCall = page(() => import("./pages/app/TestCall"), "TestCall");

export function App() {
  return (
    <AuthProvider>
      <OrgProvider>
        <FeedbackProvider>
          <BrowserRouter>
            <Routes>
              <Route element={<PublicShell />}>
                <Route index element={<Landing />} />
                <Route path="features" element={<Features />} />
                <Route path="use-cases" element={<UseCases />} />
                <Route path="pricing" element={<Pricing />} />
                <Route path="docs" element={<Docs />} />
              </Route>
              <Route path="signup" element={<Signup />} />
              <Route path="login" element={<Login />} />
              <Route path="forgot" element={<Forgot />} />
              <Route path="reset-password" element={<ResetPassword />} />

              <Route path="app" element={<RequireLogin />}>
                {/* the test call is full screen: no sidebar, just the agent and you */}
                <Route element={<RequireOrg />}>
                  <Route path="agents/:id/call" element={<Lazy><TestCall /></Lazy>} />
                </Route>
                <Route element={<AppShell />}>
                  <Route path="onboarding" element={<Lazy><Onboarding /></Lazy>} />
                  <Route element={<RequireOrg />}>
                    <Route index element={<Navigate to="agents" replace />} />
                    <Route path="agents" element={<Lazy><Agents /></Lazy>} />
                    <Route path="agents/:id" element={<Lazy><AgentBuilder /></Lazy>} />
                    <Route path="knowledge" element={<Lazy><Knowledge /></Lazy>} />
                    <Route path="numbers" element={<Lazy><Numbers /></Lazy>} />
                    <Route path="live" element={<Lazy><Live /></Lazy>} />
                    <Route path="calls" element={<Lazy><Calls /></Lazy>} />
                    <Route path="calls/:id" element={<Lazy><CallDetail /></Lazy>} />
                    <Route path="scheduled" element={<Lazy><Scheduled /></Lazy>} />
                    <Route path="campaigns" element={<Lazy><Campaigns /></Lazy>} />
                    <Route path="campaigns/new" element={<Lazy><CampaignBuilder /></Lazy>} />
                    <Route path="campaigns/:id" element={<Lazy><CampaignBuilder /></Lazy>} />
                    <Route path="bookings" element={<Lazy><Bookings /></Lazy>} />
                    <Route path="contacts" element={<Lazy><Contacts /></Lazy>} />
                    <Route path="calendar" element={<Lazy><Calendar /></Lazy>} />
                    <Route path="analytics" element={<Lazy><Analytics /></Lazy>} />
                    <Route path="evals" element={<Lazy><Evals /></Lazy>} />
                    <Route path="integrations" element={<Lazy><Integrations /></Lazy>} />
                    <Route path="settings" element={<Lazy><Settings /></Lazy>} />
                  </Route>
                </Route>
              </Route>
              <Route path="*" element={<NotFound />} />
            </Routes>
          </BrowserRouter>
        </FeedbackProvider>
      </OrgProvider>
    </AuthProvider>
  );
}

function Lazy({ children }: { children: ReactNode }) {
  return <Suspense fallback={<Loading />}>{children}</Suspense>;
}

function Centered({ children }: { children: ReactNode }) {
  return <div className="container" style={{ paddingBlock: "var(--space-3xl)", maxWidth: 640 }}>{children}</div>;
}

function RequireLogin() {
  const { ready, signedIn, configError } = useAuth();
  const location = useLocation();
  if (configError) return <Centered><ErrorState error={new Error(configError)} retry={() => window.location.reload()} /></Centered>;
  if (!ready) return <Centered><Loading /></Centered>;
  if (!signedIn) return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  return <Outlet />;
}

function RequireOrg() {
  const { me, org, loading, error, refresh } = useOrg();
  if (error && !me) return <ErrorState error={error} retry={() => void refresh()} />;
  if (loading && !me) return <Loading />;
  if (!org) return <Navigate to="/app/onboarding" replace />;
  return <Outlet />;
}

function NotFound() {
  return (
    <Centered>
      <div className="state">
        <h2>No page here</h2>
        <p className="muted">The link may be old. Go to the start page or the app.</p>
        <div style={{ display: "flex", gap: 8 }}>
          <a className="btn btn--card btn--sm" href="/">Start page</a>
          <a className="btn btn--ink btn--sm" href="/app">Open the app</a>
        </div>
      </div>
    </Centered>
  );
}
