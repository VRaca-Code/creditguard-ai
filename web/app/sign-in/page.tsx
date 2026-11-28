"use client";
import { useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { ShieldHalf } from "lucide-react";
import { api, setToken } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Alert } from "@/components/ui/field";

export default function SignIn() {
  const router = useRouter();
  const users = useQuery({ queryKey: ["demo-users"], queryFn: api.demoUsers, retry: false });
  const [error, setError] = useState<string | null>(null);
  async function signIn(id: string) {
    try {
      setToken((await api.demoToken(id)).access_token);
      router.replace("/overview");
    } catch (e: any) {
      setError(e.message);
    }
  }
  return (
    <main className="mx-auto mt-24 max-w-xl px-6">
      <div className="mb-6 flex items-center gap-3">
        <ShieldHalf className="size-8 text-action" aria-hidden />
        <div>
          <h1 className="text-xl font-semibold">CreditGuard AI</h1>
          <p className="text-sm text-ink-2">Intelligent Corporate Credit Underwriting Platform</p>
        </div>
      </div>
      <p className="mb-4 text-sm text-ink-2">Sign in as a synthetic demonstration user. In production, sign-in uses your organisation&apos;s
        identity provider (OIDC).</p>
      {users.isError && <Alert tone="warn">The demo identity provider is not enabled (AUTH_MODE is not demo).</Alert>}
      <ul className="grid gap-2">
        {users.data?.map((u) => (
          <li key={u.sub}>
            <Button className="w-full justify-between" onClick={() => signIn(u.sub)}>
              <span>{u.name}</span>
              <span className="text-xs font-normal text-ink-2">{u.roles.join(", ").replace(/_/g, " ")} · {u.org}</span>
            </Button>
          </li>
        ))}
      </ul>
      {error && <Alert tone="bad" className="mt-4">{error}</Alert>}
    </main>
  );
}
