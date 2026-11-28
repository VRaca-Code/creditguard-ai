// The backend configuration and the signed-in identity, fetched once and shared by every screen.
import { useEffect, useState } from "react";
import { api, AppConfig, Me } from "./api";

let cached: AppConfig | null = null;
let me: Me | null | undefined;

export function useConfig(): AppConfig | null {
  const [c, setC] = useState<AppConfig | null>(cached);
  useEffect(() => {
    if (!cached) api.config().then((x) => { cached = x; setC(x); }).catch(() => {});
  }, []);
  return c;
}

export function useMe(): Me | null {
  const [m, setM] = useState<Me | null>(me ?? null);
  useEffect(() => {
    if (me === undefined) api.me().then((x) => { me = x; setM(x); }).catch(() => { me = null; });
  }, []);
  return m;
}

export function resetIdentity() { me = undefined; cached = null; }
