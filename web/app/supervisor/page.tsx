"use client";

// Supervisor queue: approve, edit the amount, or reject. Plus a small health panel.

import { useCallback, useEffect, useState } from "react";
import PolicyLink from "@/components/PolicyLink";
import { api, dollars, type Metrics, type Proposal } from "@/lib/api";
import { useSession } from "@/lib/session";

export default function SupervisorPage() {
  const { user } = useSession();
  const [status, setStatus] = useState("pending");
  const [items, setItems] = useState<Proposal[]>([]);
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<number | null>(null);
  const [editing, setEditing] = useState<number | null>(null);
  const [editAmount, setEditAmount] = useState("");

  const load = useCallback(async () => {
    if (!user || user.role !== "supervisor") return;
    try {
      setItems(await api.proposals(user.username, status));
      setMetrics(await api.metrics(user.username));
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }, [user, status]);

  useEffect(() => {
    load();
  }, [load]);

  async function decide(id: number, decision: "approve" | "reject" | "edit", cents?: number) {
    if (!user) return;
    setBusy(id);
    try {
      await api.decide(user.username, id, decision, cents);
      setEditing(null);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      await load();
    } finally {
      setBusy(null);
    }
  }

  if (user && user.role !== "supervisor") {
    return (
      <section className="panel">
        <h2>Supervisor queue</h2>
        <p className="error" role="alert">
          This page needs the supervisor role. You are signed in as {user.username} ({user.role}). Switch user in the header.
        </p>
      </section>
    );
  }

  return (
    <div style={{ display: "grid", gap: "1rem" }}>
      {metrics && (
        <section className="panel" aria-label="Health">
          <h2>Health</h2>
          <p className="muted" style={{ display: "flex", gap: "1.5rem", flexWrap: "wrap", margin: 0 }}>
            <span>{metrics.requests} requests</span>
            <span>p95 model call {metrics.p95_model_latency_ms} ms</span>
            <span>tool error rate {(metrics.tool_error_rate * 100).toFixed(0)}%</span>
            <span>{metrics.agent_escalations} escalations</span>
            <span>
              approval rate {metrics.approval_rate === null ? "n/a" : `${(metrics.approval_rate * 100).toFixed(0)}%`}
            </span>
            <span>👍 {metrics.feedback.up} · 👎 {metrics.feedback.down}</span>
            <span>{metrics.input_tokens + metrics.output_tokens} tokens</span>
          </p>
        </section>
      )}

      <section className="panel">
        <div style={{ display: "flex", alignItems: "center", gap: "1rem" }}>
          <h2 style={{ margin: 0 }}>Compensation proposals</h2>
          <select value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Status filter">
            <option value="pending">Pending</option>
            <option value="approved">Approved</option>
            <option value="rejected">Rejected</option>
          </select>
        </div>
        {error && <p className="error" role="alert">{error}</p>}
        {items.length === 0 && !error && <p className="muted">Nothing here.</p>}
        {items.length > 0 && (
          <table style={{ width: "100%", borderCollapse: "collapse" }}>
            <thead>
              <tr>
                <th align="left">Booking</th><th align="left">Amount</th><th align="left">Reason</th>
                <th align="left">Sources</th><th align="left">By</th><th />
              </tr>
            </thead>
            <tbody>
              {items.map((p) => (
                <tr key={p.id} style={{ verticalAlign: "top", borderTop: "1px solid var(--line)" }}>
                  <td>{p.booking_id}</td>
                  <td>{dollars(p.amount_cents)}</td>
                  <td>{p.reason}</td>
                  <td>{p.citations.map((c) => user && <PolicyLink key={c} user={user.username} docId={c} />)}</td>
                  <td>{p.created_by}{p.decided_by ? ` → ${p.decided_by}` : ""}</td>
                  <td>
                    {p.status === "pending" ? (
                      editing === p.id ? (
                        <form
                          style={{ display: "flex", gap: ".4rem" }}
                          onSubmit={(e) => {
                            e.preventDefault();
                            decide(p.id, "edit", Math.round(parseFloat(editAmount) * 100));
                          }}
                        >
                          <input
                            style={{ width: "6rem" }}
                            type="number" step="0.01" min="0"
                            value={editAmount}
                            onChange={(e) => setEditAmount(e.target.value)}
                            aria-label="New amount in dollars"
                            required
                          />
                          <button type="submit" disabled={busy === p.id}>Save & approve</button>
                          <button type="button" className="ghost" onClick={() => setEditing(null)}>Cancel</button>
                        </form>
                      ) : (
                        <div style={{ display: "flex", gap: ".4rem" }}>
                          <button onClick={() => decide(p.id, "approve")} disabled={busy === p.id}>Approve</button>
                          <button
                            className="ghost"
                            onClick={() => { setEditing(p.id); setEditAmount((p.amount_cents / 100).toFixed(2)); }}
                            disabled={busy === p.id}
                          >Edit</button>
                          <button className="ghost" onClick={() => decide(p.id, "reject")} disabled={busy === p.id}>Reject</button>
                        </div>
                      )
                    ) : (
                      <span className="muted">{p.status}</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </div>
  );
}
