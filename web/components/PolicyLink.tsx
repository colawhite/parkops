"use client";

import { useState } from "react";
import { api, type PolicyDoc } from "@/lib/api";

// A citation chip. Click to read the policy text the answer relied on.
export default function PolicyLink({ user, docId }: { user: string; docId: string }) {
  const [doc, setDoc] = useState<PolicyDoc | null>(null);
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function toggle() {
    if (!open && !doc) {
      try {
        setDoc(await api.policy(user, docId));
      } catch (e) {
        setError(e instanceof Error ? e.message : String(e));
      }
    }
    setOpen(!open);
  }

  return (
    <div>
      <button className="link" onClick={toggle} aria-expanded={open}>
        {docId}
      </button>
      {open && (
        <div className="policy" role="region" aria-label={`Policy ${docId}`}>
          {error && <p className="error">{error}</p>}
          {doc?.superseded && <p className="error">This policy has been superseded.</p>}
          {doc?.sections.map((s, i) => (
            <p key={i} style={{ whiteSpace: "pre-wrap" }}>{s.body}</p>
          ))}
        </div>
      )}
    </div>
  );
}
