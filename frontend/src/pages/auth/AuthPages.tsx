// Sign up, log in, forgot password and set a new password. All four talk to Supabase Auth through
// lib/auth.tsx; on a dev-auth server (no Supabase) they say so and link straight into the app.
import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router";

import { TextField } from "../../components/ui";
import { useAuth } from "../../lib/auth";
import { ExampleSlip } from "../public/ExampleSlip";

function AuthLayout({ children }: { children: ReactNode }) {
  return (
    <main className="auth">
      <div className="left desk">
        <Link className="wordmark" to="/">Relay</Link>
        <div style={{ maxWidth: 520 }}><ExampleSlip /></div>
        <p className="small muted">Every call leaves a slip like this: what was said, what the agent did, and how long each step took.</p>
      </div>
      <div className="formcol">{children}</div>
    </main>
  );
}

function DevNotice() {
  return (
    <div className="notice" role="status">
      This server runs with dev auth (AUTH_MODE=dev): there is no login. <Link to="/app">Open the app</Link>.
    </div>
  );
}

function useSubmit() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await fn();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong");
    } finally {
      setBusy(false);
    }
  };
  return { busy, error, run };
}

function GoogleButton() {
  const { signInWithGoogle, isDev } = useAuth();
  const { busy, error, run } = useSubmit();
  return (
    <>
      <button type="button" className="btn btn--card" disabled={busy || isDev} onClick={() => void run(signInWithGoogle)}>
        Continue with Google
      </button>
      {error ? <span className="err">{error}</span> : null}
    </>
  );
}

export function Signup() {
  const { signUp, isDev, signedIn, ready } = useAuth();
  const navigate = useNavigate();
  const { busy, error, run } = useSubmit();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [sent, setSent] = useState(false);
  const short = password.length > 0 && password.length < 10;

  if (ready && signedIn && !isDev) return <Navigate to="/app" replace />;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (short) return;
    void run(async () => {
      const { needsConfirmation } = await signUp(email, password, name);
      if (needsConfirmation) setSent(true);
      else navigate("/app/onboarding");
    });
  };

  return (
    <AuthLayout>
      <form onSubmit={submit} noValidate>
        <h1>Create your account</h1>
        <p className="muted small">Free to build and test. No card.</p>
        {isDev ? <DevNotice /> : null}
        <GoogleButton />
        <div className="or">or</div>
        <TextField label="Your name" autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} required />
        <TextField label="Work email" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
        <TextField
          label="Password"
          type="password"
          autoComplete="new-password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          hint="At least 10 characters."
          error={short ? "That is shorter than 10 characters." : undefined}
          required
        />
        {error ? <span className="err" role="alert">{error}</span> : null}
        {sent ? <div className="notice">Check your email: the link there confirms your account and signs you in.</div> : null}
        <button className="btn btn--ink" type="submit" disabled={busy || isDev || !email || !password}>
          {busy ? "Creating…" : "Create account"}
        </button>
        <p className="small muted">Have an account? <Link to="/login">Log in</Link></p>
      </form>
    </AuthLayout>
  );
}

export function Login() {
  const { signIn, isDev, signedIn, ready } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const from = (location.state as { from?: string } | null)?.from ?? "/app";
  const { busy, error, run } = useSubmit();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");

  if (ready && signedIn && !isDev) return <Navigate to={from} replace />;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => {
      await signIn(email, password);
      navigate(from, { replace: true });
    });
  };

  return (
    <AuthLayout>
      <form onSubmit={submit} noValidate>
        <h1>Log in</h1>
        {isDev ? <DevNotice /> : null}
        <GoogleButton />
        <div className="or">or</div>
        <TextField label="Email" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
        <TextField
          label="Password"
          type="password"
          autoComplete="current-password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          error={error ?? undefined}
          required
        />
        <button className="btn btn--ink" type="submit" disabled={busy || isDev || !email || !password}>
          {busy ? "Logging in…" : "Log in"}
        </button>
        <p className="small muted">
          <Link to="/forgot">Forgot password?</Link> New here? <Link to="/signup">Sign up</Link>
        </p>
      </form>
    </AuthLayout>
  );
}

export function Forgot() {
  const { sendReset, isDev } = useAuth();
  const { busy, error, run } = useSubmit();
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => {
      await sendReset(email);
      setSent(true);
    });
  };

  return (
    <AuthLayout>
      <form onSubmit={submit} noValidate>
        <h1>Reset your password</h1>
        <p className="muted small">We will email a link that works for one hour.</p>
        {isDev ? <DevNotice /> : null}
        <TextField label="Email" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
        {error ? <span className="err" role="alert">{error}</span> : null}
        <button className="btn btn--ink" type="submit" disabled={busy || isDev || !email}>
          {busy ? "Sending…" : "Send reset link"}
        </button>
        {sent ? <div className="notice" role="status">Sent. If that email has an account, the link is on its way.</div> : null}
        <p className="small muted"><Link to="/login">Back to log in</Link></p>
      </form>
    </AuthLayout>
  );
}

/** Where the reset email lands: Supabase signs the user in with a recovery session, then they pick a password. */
export function ResetPassword() {
  const { updatePassword, signedIn, ready, isDev } = useAuth();
  const navigate = useNavigate();
  const { busy, error, run } = useSubmit();
  const [password, setPassword] = useState("");
  const [again, setAgain] = useState("");
  const [waited, setWaited] = useState(false);

  useEffect(() => {
    const t = window.setTimeout(() => setWaited(true), 2500); // the recovery session arrives from the URL
    return () => window.clearTimeout(t);
  }, []);

  const mismatch = again.length > 0 && again !== password;
  const short = password.length > 0 && password.length < 10;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (mismatch || short) return;
    void run(async () => {
      await updatePassword(password);
      navigate("/app", { replace: true });
    });
  };

  return (
    <AuthLayout>
      <form onSubmit={submit} noValidate>
        <h1>Choose a new password</h1>
        {isDev ? <DevNotice /> : null}
        {ready && !signedIn && waited && !isDev ? (
          <div className="notice notice--warn">This reset link has expired or was already used. <Link to="/forgot">Send a new one</Link>.</div>
        ) : null}
        <TextField
          label="New password"
          type="password"
          autoComplete="new-password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          hint="At least 10 characters."
          error={short ? "That is shorter than 10 characters." : undefined}
        />
        <TextField
          label="New password again"
          type="password"
          autoComplete="new-password"
          value={again}
          onChange={(e) => setAgain(e.target.value)}
          error={mismatch ? "The two passwords are different." : undefined}
        />
        {error ? <span className="err" role="alert">{error}</span> : null}
        <button className="btn btn--ink" type="submit" disabled={busy || isDev || !signedIn || !password}>
          {busy ? "Saving…" : "Save password"}
        </button>
      </form>
    </AuthLayout>
  );
}
