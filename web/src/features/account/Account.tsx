import { useState } from "react";
import type { Me } from "../../api/client";
import { forgetStored } from "../../app/storage";
import { Logo, TAGLINE } from "../../components/Logo";

/** Who is signed in. The owner also sees who else has a place. */
export function Account({ me, onChange }: { me: Me; onChange: (id: string, allowed: boolean) => void }) {
  const others = me.people ?? [];
  const taken = 1 + others.filter((p) => p.allowed).length;
  const [open, setOpen] = useState(false); // on a phone; wider screens always show it all
  return (
    <>
    <div className="account small">
      <p>
        <span>{me.name}</span>
        <a href="/.auth/logout?post_logout_redirect_uri=/signed-out.html" onClick={forgetStored}>Sign out</a>
      </p>
    </div>
    <button type="button" className="account-toggle" aria-expanded={open} aria-controls="account-more" onClick={() => setOpen(!open)}>
      More
    </button>
    <div id="account-more" className={open ? "account account-more small is-open" : "account account-more small"}>
      {me.people && (
        <details>
          <summary>People ({taken} of {me.places})</summary>
          {others.length === 0 && <p>Only you so far. Share the link to invite others.</p>}
          <ul>
            {others.map((person) => (
              <li key={person.id}>
                <span>{person.name}{!person.allowed && " (removed)"}</span>
                <button type="button" className="link" aria-label={`${person.allowed ? "Remove" : "Let back in"} ${person.name}`} onClick={() => onChange(person.id, !person.allowed)}>
                  {person.allowed ? "Remove" : "Let back in"}
                </button>
              </li>
            ))}
          </ul>
        </details>
      )}
      <div className="account-links">
        <a href="/how-it-works.html">How it works</a>
        <a href="/privacy.html">Privacy notice</a>
      </div>
    </div>
    </>
  );
}

/** Shown in place of the app to someone who has not signed in. App Service does the signing in. */
export function SignIn() {
  return (
    <main className="no-place">
      <Logo size={168} />
      <h1>Ask-a-Lotl</h1>
      <p className="tagline-large">{TAGLINE}</p>
      <p>Find a research topic worth your curiosity. Sign in to start.</p>
      <a className="sign-in" href="/.auth/login/google?post_login_redirect_uri=/">Continue with Google</a>
      <a className="sign-in" href="/.auth/login/aad?post_login_redirect_uri=/">Continue with Microsoft</a>
      <a className="small" href="/how-it-works.html">How it works</a>
      <a className="small" href="/privacy.html">Privacy notice</a>
    </main>
  );
}

/** Shown in place of the app to someone who signed in but has no place. */
export function NoPlace({ name }: { name: string | null }) {
  return (
    <main className="no-place">
      <Logo size={120} />
      <h1>No place is free</h1>
      <p>All places in this app are taken, or yours was removed. Ask the person who shared the link.</p>
      <p className="quiet">Signed in as {name}</p>
      <a href="/.auth/logout?post_logout_redirect_uri=/" onClick={forgetStored}>Use another account</a>
    </main>
  );
}
