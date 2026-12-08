"use client";

import Link from "next/link";
import { useSession } from "@/lib/session";

export default function Header() {
  const { user, users, setUser } = useSession();
  return (
    <header>
      <strong>ParkOps Copilot</strong>
      <span className="muted">Lumen Bay</span>
      <nav style={{ marginLeft: "auto", display: "flex", gap: "1rem", alignItems: "center" }}>
        <Link href="/">Staff</Link>
        <Link href="/supervisor">Supervisor queue</Link>
        <label className="muted" style={{ display: "flex", gap: ".4rem", alignItems: "center" }}>
          Signed in as
          <select
            value={user?.username ?? ""}
            onChange={(e) => {
              const u = users.find((x) => x.username === e.target.value);
              if (u) setUser(u);
            }}
            aria-label="Demo user"
          >
            {users.map((u) => (
              <option key={u.username} value={u.username}>
                {u.username} ({u.role})
              </option>
            ))}
          </select>
        </label>
      </nav>
    </header>
  );
}
