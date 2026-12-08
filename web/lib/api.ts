// Thin typed client for the FastAPI service. Types mirror api/app/schemas.py.

export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type Citation = { doc_id: string; heading?: string | null };

export type ChatResponse = {
  request_id: string;
  answer: string;
  citations: Citation[];
  proposal_id: number | null;
  policy_silent: boolean;
  prompt_version: string;
};

export type Booking = {
  id: string;
  guest_name: string;
  visit_date: string;
  amount_cents: number;
  status: string;
};

export type Proposal = {
  id: number;
  booking_id: string;
  amount_cents: number;
  reason: string;
  citations: string[];
  status: "pending" | "approved" | "rejected";
  created_by: string;
  decided_by: string | null;
  created_at: string;
};

export type PolicyDoc = {
  doc_id: string;
  superseded: boolean;
  sections: { heading: string | null; body: string; effective_date: string }[];
};

export type Metrics = {
  requests: number;
  input_tokens: number;
  output_tokens: number;
  p95_model_latency_ms: number;
  tool_error_rate: number;
  agent_escalations: number;
  proposals: { pending: number; approved: number; rejected: number };
  approval_rate: number | null;
  feedback: { up: number; down: number };
};

export type DemoUser = { username: string; role: "staff" | "supervisor" };

// Demo auth: the API accepts "Bearer demo:<username>". Replace with SSO before sharing publicly.
function headers(user: string): HeadersInit {
  return { "Content-Type": "application/json", Authorization: `Bearer demo:${user}` };
}

// FastAPI errors look like {"detail": "..."}; show just the sentence.
async function errorText(res: Response): Promise<string> {
  const text = await res.text();
  try {
    const d = JSON.parse(text).detail;
    return typeof d === "string" ? d : JSON.stringify(d);
  } catch {
    return text || res.statusText;
  }
}

async function call<T>(path: string, user: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_URL}${path}`, { ...init, headers: headers(user) });
  if (!res.ok) throw new Error(await errorText(res));
  return res.json() as Promise<T>;
}

export const api = {
  demoUsers: async (): Promise<DemoUser[]> => (await fetch(`${API_URL}/demo-users`)).json(),
  chat: (user: string, message: string, booking_id?: string) =>
    call<ChatResponse>("/chat", user, {
      method: "POST",
      body: JSON.stringify({ message, booking_id }),
    }),
  booking: (user: string, id: string) => call<Booking>(`/bookings/${encodeURIComponent(id)}`, user),
  policy: (user: string, docId: string) => call<PolicyDoc>(`/policies/${encodeURIComponent(docId)}`, user),
  feedback: (user: string, request_id: string, rating: 1 | -1, comment?: string) =>
    call<{ saved: boolean }>("/feedback", user, {
      method: "POST",
      body: JSON.stringify({ request_id, rating, comment }),
    }),
  proposals: (user: string, status: string = "pending") =>
    call<Proposal[]>(`/proposals?status=${status}`, user),
  decide: (user: string, id: number, decision: "approve" | "reject" | "edit", amount_cents?: number) =>
    call<Proposal>(`/proposals/${id}/decision`, user, {
      method: "POST",
      body: JSON.stringify({ decision, amount_cents, idempotency_key: crypto.randomUUID() }),
    }),
  metrics: (user: string) => call<Metrics>("/metrics", user),
};

export const dollars = (cents: number) => `$${(cents / 100).toFixed(2)}`;
