"use client";

// Staff screen: ask a question about a guest issue, read the cited answer, rate it.

import { useEffect, useState } from "react";
import PolicyLink from "@/components/PolicyLink";
import { api, dollars, type Booking, type ChatResponse } from "@/lib/api";
import { useSession } from "@/lib/session";

export default function StaffPage() {
  const { user, error: sessionError } = useSession();
  const [message, setMessage] = useState("");
  const [bookingId, setBookingId] = useState("");
  const [booking, setBooking] = useState<Booking | null>(null);
  const [bookingError, setBookingError] = useState<string | null>(null);
  const [result, setResult] = useState<ChatResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [rated, setRated] = useState<1 | -1 | null>(null);

  // Load the booking panel once an id has been typed (debounced).
  useEffect(() => {
    setBooking(null);
    setBookingError(null);
    const id = bookingId.trim();
    if (!id || !user) return;
    const t = setTimeout(() => {
      api.booking(user.username, id).then(setBooking).catch((e) => setBookingError(e.message));
    }, 400);
    return () => clearTimeout(t);
  }, [bookingId, user]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!user) return;
    setLoading(true);
    setError(null);
    setResult(null);
    setRated(null);
    try {
      setResult(await api.chat(user.username, message, bookingId.trim() || undefined));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }

  async function rate(rating: 1 | -1) {
    if (!user || !result) return;
    try {
      await api.feedback(user.username, result.request_id, rating);
      setRated(rating);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  return (
    <div className="grid">
      <section className="panel" aria-label="Chat">
        <h2>Describe the guest issue</h2>
        {sessionError && <p className="error" role="alert">{sessionError}</p>}
        <form onSubmit={submit} style={{ display: "grid", gap: ".75rem" }}>
          <label>
            Booking id (optional)
            <input value={bookingId} onChange={(e) => setBookingId(e.target.value)} placeholder="B102" />
          </label>
          <label>
            Issue
            <textarea
              rows={4}
              value={message}
              maxLength={4000}
              onChange={(e) => setMessage(e.target.value)}
              placeholder="Ride closed all day. What can I offer?"
              required
            />
          </label>
          <button type="submit" disabled={loading || !user}>{loading ? "Working…" : "Ask Copilot"}</button>
        </form>

        {error && <p className="error" role="alert">{error}</p>}
        {!result && !error && !loading && <p className="muted">No case yet. Describe a guest problem to start.</p>}
        {loading && <p className="muted" aria-live="polite">Reading the policies and the booking…</p>}

        {result && (
          <article aria-live="polite">
            {result.policy_silent && (
              <p className="notice"><strong>Policy does not cover this.</strong> Ask a supervisor.</p>
            )}
            <p style={{ whiteSpace: "pre-wrap" }}>{result.answer}</p>
            {result.citations.length > 0 && (
              <>
                <h3>Sources</h3>
                {result.citations.map((c) => user && (
                  <PolicyLink key={c.doc_id} user={user.username} docId={c.doc_id} />
                ))}
              </>
            )}
            {result.proposal_id && (
              <p className="notice">Proposal #{result.proposal_id} sent for supervisor approval. Nothing is paid until it is approved.</p>
            )}
            <div style={{ display: "flex", gap: ".5rem", alignItems: "center" }}>
              <span className="muted">Was this helpful?</span>
              <button className="ghost" onClick={() => rate(1)} disabled={rated !== null} aria-label="Helpful">👍</button>
              <button className="ghost" onClick={() => rate(-1)} disabled={rated !== null} aria-label="Not helpful">👎</button>
              {rated !== null && <span className="muted">Thanks, saved.</span>}
            </div>
            <p className="muted">prompt {result.prompt_version} · request {result.request_id}</p>
          </article>
        )}
      </section>

      <aside className="panel" aria-label="Booking">
        <h2>Booking</h2>
        {!bookingId.trim() && <p className="muted">Enter a booking id to see its details.</p>}
        {bookingError && <p className="error">{bookingError}</p>}
        {booking && (
          <dl>
            <dt>Id</dt><dd>{booking.id}</dd>
            <dt>Guest</dt><dd>{booking.guest_name}</dd>
            <dt>Visit date</dt><dd>{booking.visit_date}</dd>
            <dt>Amount paid</dt><dd>{dollars(booking.amount_cents)}</dd>
            <dt>Status</dt><dd>{booking.status}</dd>
          </dl>
        )}
      </aside>
    </div>
  );
}
