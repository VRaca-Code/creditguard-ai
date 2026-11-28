import { useSyncExternalStore } from "react";
const sub = (cb: () => void) => { addEventListener("hashchange", cb); return () => removeEventListener("hashchange", cb); };
const hash = () => location.hash.slice(1) || "/overview";
const useHash = () => useSyncExternalStore(sub, hash, hash);
export const usePathname = () => useHash().split("?")[0];
export function useSearchParams() { const q = useHash().split("?")[1] ?? ""; return new URLSearchParams(q); }
export function useRouter() { return { push: (h: string) => { location.hash = h; }, replace: (h: string) => { location.hash = h; } }; }
export function useParams() { const p = usePathname().split("/"); return { id: p[2], thread: p[2] }; }
export function redirect(h: string): never { location.hash = h; throw new Error("redirect"); }
