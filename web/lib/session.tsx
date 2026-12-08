"use client";

import { createContext, useContext, useEffect, useState } from "react";
import { api, type DemoUser } from "./api";

type Session = { user: DemoUser | null; users: DemoUser[]; setUser: (u: DemoUser) => void; error: string | null };

const Ctx = createContext<Session>({ user: null, users: [], setUser: () => {}, error: null });
const KEY = "parkops_user";

export function SessionProvider({ children }: { children: React.ReactNode }) {
  const [users, setUsers] = useState<DemoUser[]>([]);
  const [user, setUserState] = useState<DemoUser | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .demoUsers()
      .then((list) => {
        setUsers(list);
        let saved: string | null = null;
        try {
          saved = localStorage.getItem(KEY);
        } catch {}
        setUserState(list.find((u) => u.username === saved) ?? list[0] ?? null);
      })
      .catch(() => setError("Cannot reach the API. Is it running on " + (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000") + "?"));
  }, []);

  function setUser(u: DemoUser) {
    setUserState(u);
    try {
      localStorage.setItem(KEY, u.username);
    } catch {}
  }

  return <Ctx.Provider value={{ user, users, setUser, error }}>{children}</Ctx.Provider>;
}

export const useSession = () => useContext(Ctx);
