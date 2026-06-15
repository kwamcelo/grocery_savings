"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  BarChart3,
  ChevronDown,
  LogOut,
  ReceiptText,
  Search,
  Upload,
  UserRound,
} from "lucide-react";
import { useAuth } from "@/components/AuthProvider";

const links = [
  { href: "/", label: "Home", icon: ReceiptText },
  { href: "/upload", label: "Upload", icon: Upload },
  { href: "/search", label: "Search", icon: Search },
  { href: "/compare", label: "Compare", icon: BarChart3 },
];

export function AppNav() {
  const { user, signOut } = useAuth();
  const [isAccountMenuOpen, setIsAccountMenuOpen] = useState(false);
  const accountMenuRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    function handleClickOutside(event: MouseEvent) {
      if (
        accountMenuRef.current &&
        !accountMenuRef.current.contains(event.target as Node)
      ) {
        setIsAccountMenuOpen(false);
      }
    }

    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  async function handleSignOut() {
    setIsAccountMenuOpen(false);
    await signOut();
  }

  return (
    <header className="app-header">
      <Link className="brand" href="/">
        Grocery Savings
      </Link>
      <nav className="nav-links" aria-label="Main navigation">
        {links.map((link) => {
          const Icon = link.icon;
          return (
            <Link key={link.href} href={link.href}>
              <Icon size={18} aria-hidden="true" />
              <span>{link.label}</span>
            </Link>
          );
        })}
        {user ? (
          <div className="account-menu" ref={accountMenuRef}>
            <button
              aria-expanded={isAccountMenuOpen}
              aria-haspopup="menu"
              className="nav-auth-button"
              type="button"
              onClick={() => setIsAccountMenuOpen((current) => !current)}
            >
              <UserRound size={18} aria-hidden="true" />
              <span>Account</span>
              <ChevronDown size={15} aria-hidden="true" />
            </button>
            {isAccountMenuOpen ? (
              <div className="account-dropdown" role="menu">
                <Link
                  href="/account/details"
                  role="menuitem"
                  onClick={() => setIsAccountMenuOpen(false)}
                >
                  <UserRound size={17} aria-hidden="true" />
                  <span>Account details</span>
                </Link>
                <button type="button" role="menuitem" onClick={handleSignOut}>
                  <LogOut size={17} aria-hidden="true" />
                  <span>Sign out</span>
                </button>
              </div>
            ) : null}
          </div>
        ) : (
          <Link href="/account">
            <UserRound size={18} aria-hidden="true" />
            <span>Account</span>
          </Link>
        )}
      </nav>
    </header>
  );
}
