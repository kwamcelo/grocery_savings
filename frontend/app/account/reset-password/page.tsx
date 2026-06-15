"use client";

import { FormEvent, useState } from "react";
import Link from "next/link";
import { Save } from "lucide-react";
import { validateNewPassword } from "@/lib/password";
import { isSupabaseConfigured, supabase } from "@/lib/supabase";

export default function ResetPasswordPage() {
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  async function handleResetPassword(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!supabase) return;

    const passwordError = validateNewPassword(password, confirmPassword);
    if (passwordError) {
      setError(passwordError);
      return;
    }

    setIsSubmitting(true);
    setError(null);
    setMessage(null);

    const { error: updateError } = await supabase.auth.updateUser({ password });
    setIsSubmitting(false);

    if (updateError) {
      setError(updateError.message);
      return;
    }

    setPassword("");
    setConfirmPassword("");
    setMessage("Password updated. You can sign in with your new password.");
  }

  if (!isSupabaseConfigured) {
    return (
      <div className="stack">
        <section className="page-title">
          <div>
            <h1>Reset password</h1>
            <p>Sign-in is not set up yet. Add your Supabase settings to the app first.</p>
          </div>
        </section>
      </div>
    );
  }

  return (
    <div className="stack">
      <section className="page-title">
        <div>
          <h1>Reset password</h1>
          <p>Enter a new password for your account.</p>
        </div>
      </section>

      <section className="panel stack">
        <form className="auth-form" onSubmit={handleResetPassword}>
          <label>
            New password
            <input
              type="password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              autoComplete="new-password"
            />
          </label>
          <label>
            Confirm new password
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
          <div className="actions">
            <button disabled={isSubmitting} type="submit">
              <Save size={18} aria-hidden="true" />
              {isSubmitting ? "Updating..." : "Update password"}
            </button>
          </div>
        </form>

        {error ? <p className="error">{error}</p> : null}
        {message ? <p className="save-status">{message}</p> : null}

        <Link className="button secondary" href="/account">
          Back to account
        </Link>
      </section>
    </div>
  );
}
