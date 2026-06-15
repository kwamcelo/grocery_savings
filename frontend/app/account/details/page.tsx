"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { Shield, Trash2, X } from "lucide-react";
import { useAuth } from "@/components/AuthProvider";
import {
  Account,
  deleteAccount,
  fetchAccount,
  updateAccountSharing,
} from "@/lib/api";

export default function AccountDetailsPage() {
  const { isLoading, user, signOut } = useAuth();
  const [account, setAccount] = useState<Account | null>(null);
  const [isAccountLoading, setIsAccountLoading] = useState(false);
  const [isSharingSaving, setIsSharingSaving] = useState(false);
  const [showDeleteConfirm, setShowDeleteConfirm] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!user) {
      setAccount(null);
      return;
    }

    let ignore = false;
    setIsAccountLoading(true);
    setError(null);
    fetchAccount()
      .then((nextAccount) => {
        if (!ignore) setAccount(nextAccount);
      })
      .catch((err) => {
        if (!ignore) {
          setError(err instanceof Error ? err.message : "Unable to load account");
        }
      })
      .finally(() => {
        if (!ignore) setIsAccountLoading(false);
      });

    return () => {
      ignore = true;
    };
  }, [user]);

  async function handleSharingToggle() {
    if (!account) return;
    setIsSharingSaving(true);
    setError(null);
    setMessage(null);

    try {
      const nextAccount = await updateAccountSharing(!account.share_prices_publicly);
      setAccount(nextAccount);
      setMessage("Sharing preference updated.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to update sharing preference");
    } finally {
      setIsSharingSaving(false);
    }
  }

  async function handleDeleteAccount() {
    setIsDeleting(true);
    setError(null);

    try {
      await deleteAccount();
      await signOut();
      setShowDeleteConfirm(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to delete account");
      setIsDeleting(false);
    }
  }

  if (isLoading) {
    return <p className="muted">Loading account...</p>;
  }

  if (!user) {
    return (
      <div className="stack">
        <section className="page-title">
          <div>
            <h1>Account details</h1>
            <p>Sign in before viewing your account details.</p>
          </div>
        </section>
        <Link className="button" href="/account">
          Go to account
        </Link>
      </div>
    );
  }

  return (
    <div className="stack">
      <section className="page-title">
        <div>
          <h1>Account details</h1>
          <p>Manage your profile, sharing preference, and app account data.</p>
        </div>
      </section>

      {error ? <p className="error">{error}</p> : null}
      {message ? <p className="save-status">{message}</p> : null}

      <section className="panel account-panel">
        <div className="account-details">
          <div>
            <span>Email</span>
            <strong>{account?.email ?? user.email ?? "Not available"}</strong>
          </div>
          <div>
            <span>Name</span>
            <strong>{account?.display_name ?? user.user_metadata?.full_name ?? "Not set"}</strong>
          </div>
          <div>
            <span>Member since</span>
            <strong>{account ? formatAccountDate(account.created_at) : "Loading..."}</strong>
          </div>
        </div>

        <label className="privacy-choice account-sharing">
          <input
            type="checkbox"
            checked={account?.share_prices_publicly ?? false}
            disabled={!account || isAccountLoading || isSharingSaving}
            onChange={handleSharingToggle}
          />
          <span>
            Share item prices with others
            <small>
              When this is on, saved item prices, store, and date can appear in
              search and comparison for other signed-in users. Your full receipts
              and total spending stay private.
            </small>
          </span>
        </label>

        <div className="actions account-actions">
          <button
            className="danger"
            type="button"
            onClick={() => setShowDeleteConfirm(true)}
          >
            <Trash2 size={18} aria-hidden="true" />
            Delete account
          </button>
        </div>
      </section>

      {showDeleteConfirm ? (
        <div className="modal-backdrop" role="presentation">
          <section
            aria-labelledby="delete-account-title"
            aria-modal="true"
            className="modal"
            role="dialog"
          >
            <button
              aria-label="Close"
              className="icon-button modal-close"
              type="button"
              onClick={() => setShowDeleteConfirm(false)}
            >
              <X size={18} aria-hidden="true" />
            </button>
            <Shield size={28} aria-hidden="true" />
            <h2 id="delete-account-title">Delete account?</h2>
            <p>
              This removes your saved receipts, stores, and item prices from this
              app. This cannot be undone.
            </p>
            <div className="actions">
              <button
                className="secondary"
                disabled={isDeleting}
                type="button"
                onClick={() => setShowDeleteConfirm(false)}
              >
                Cancel
              </button>
              <button
                className="danger"
                disabled={isDeleting}
                type="button"
                onClick={handleDeleteAccount}
              >
                {isDeleting ? "Deleting..." : "Delete account"}
              </button>
            </div>
          </section>
        </div>
      ) : null}
    </div>
  );
}

function formatAccountDate(value: string): string {
  return new Intl.DateTimeFormat("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
  }).format(new Date(value));
}
