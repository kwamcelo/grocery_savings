"use client";

import { FormEvent, useState } from "react";
import Link from "next/link";
import { LogIn, Mail, UserPlus } from "lucide-react";
import { useAuth } from "@/components/AuthProvider";
import { validateNewPassword } from "@/lib/password";
import { supabase } from "@/lib/supabase";

export default function AccountPage() {
  const { isConfigured, isLoading, user, signOut } = useAuth();
  const [authMode, setAuthMode] = useState<"sign-in" | "sign-up" | "forgot-password">(
    "sign-in",
  );
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  async function submitEmailAuth(mode: "sign-in" | "sign-up" | "forgot-password") {
    if (!supabase) return;

    if (mode === "forgot-password") {
      await sendPasswordResetEmail();
      return;
    }

    if (!email.trim() || !password) {
      setError("Enter an email and password.");
      return;
    }

    if (mode === "sign-up") {
      const passwordError = validateNewPassword(password, confirmPassword);
      if (passwordError) {
        setError(passwordError);
        return;
      }
    }

    setIsSubmitting(true);
    setError(null);
    setMessage(null);

    const result =
      mode === "sign-up"
        ? await supabase.auth.signUp({ email: email.trim(), password })
        : await supabase.auth.signInWithPassword({ email: email.trim(), password });

    setIsSubmitting(false);

    if (result.error) {
      setError(result.error.message);
      return;
    }

    setMessage(
      mode === "sign-up"
        ? "Account created. Check your email if confirmation is required."
        : "Signed in.",
    );
  }

  async function sendPasswordResetEmail() {
    if (!supabase) return;

    if (!email.trim()) {
      setError("Enter your email address.");
      return;
    }

    setIsSubmitting(true);
    setError(null);
    setMessage(null);

    const { error: resetError } = await supabase.auth.resetPasswordForEmail(
      email.trim(),
      {
        redirectTo: `${window.location.origin}/account/reset-password`,
      },
    );

    setIsSubmitting(false);

    if (resetError) {
      setError(resetError.message);
      return;
    }

    setMessage("Password reset email sent. Check your inbox.");
  }

  async function handleEmailAuth(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    await submitEmailAuth(authMode);
  }

  async function handleGoogleSignIn() {
    if (!supabase) return;
    setError(null);
    await supabase.auth.signInWithOAuth({
      provider: "google",
      options: {
        redirectTo: window.location.origin,
      },
    });
  }

  if (!isConfigured) {
    return (
      <div className="stack">
        <section className="page-title">
          <div>
            <h1>Account</h1>
            <p>Sign-in is not set up yet. Add your Supabase settings to the app first.</p>
          </div>
        </section>
      </div>
    );
  }

  if (isLoading) {
    return <p className="muted">Loading account...</p>;
  }

  if (user) {
    return (
      <div className="stack">
        <section className="page-title">
          <div>
            <h1>Account</h1>
            <p>You are signed in as {user.email ?? "your account"}.</p>
          </div>
        </section>
        <section className="panel stack">
          <p className="muted">
            Use the Account menu in the top right to view details or sign out.
          </p>
          <Link className="button" href="/account/details">
            Account details
          </Link>
        </section>
      </div>
    );
  }

  return (
    <div className="stack">
      <section className="page-title">
        <div>
          <h1>Create an account</h1>
          <p>
            Save your receipts privately, or choose to share item prices so others can
            find better grocery deals nearby.
          </p>
        </div>
      </section>

      <section className="panel stack">
        <button type="button" onClick={handleGoogleSignIn}>
          <LogIn size={18} aria-hidden="true" />
          Continue with Google
        </button>

        <form className="auth-form" onSubmit={handleEmailAuth}>
          <div className="auth-mode-toggle three-options" role="group" aria-label="Account action">
            <button
              className={authMode === "sign-in" ? "active" : ""}
              type="button"
              onClick={() => {
                setAuthMode("sign-in");
                setError(null);
                setMessage(null);
              }}
            >
              Sign in
            </button>
            <button
              className={authMode === "sign-up" ? "active" : ""}
              type="button"
              onClick={() => {
                setAuthMode("sign-up");
                setError(null);
                setMessage(null);
              }}
            >
              Create account
            </button>
            <button
              className={authMode === "forgot-password" ? "active" : ""}
              type="button"
              onClick={() => {
                setAuthMode("forgot-password");
                setPassword("");
                setConfirmPassword("");
                setError(null);
                setMessage(null);
              }}
            >
              Forgot password
            </button>
          </div>

          <label>
            Email
            <input
              type="email"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              autoComplete="email"
            />
          </label>
          {authMode !== "forgot-password" ? (
            <>
              <label>
                Password
                <input
                  type="password"
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  autoComplete={authMode === "sign-up" ? "new-password" : "current-password"}
                />
              </label>
              {authMode === "sign-up" ? (
                <>
                  <label>
                    Confirm password
                    <input
                      type="password"
                      value={confirmPassword}
                      onChange={(event) => setConfirmPassword(event.target.value)}
                      autoComplete="new-password"
                    />
                  </label>
                  <p className="password-rules">
                    Password must be at least 8 characters and include uppercase,
                    lowercase, and special characters.
                  </p>
                </>
              ) : null}
            </>
          ) : null}
          <div className="actions">
            <button disabled={isSubmitting} type="submit">
              {authMode === "sign-up" ? (
                <UserPlus size={18} aria-hidden="true" />
              ) : (
                <Mail size={18} aria-hidden="true" />
              )}
              {authMode === "sign-up"
                ? "Create account"
                : authMode === "forgot-password"
                  ? "Send reset email"
                  : "Sign in"}
            </button>
          </div>
        </form>

        {error ? <p className="error">{error}</p> : null}
        {message ? <p className="save-status">{message}</p> : null}

        <p className="muted">
          If you share prices, only item prices, store, and date are used. Your full
          receipt and total spending stay private.
        </p>
      </section>
    </div>
  );
}
