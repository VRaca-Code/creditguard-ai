import { useEffect, useState, useSyncExternalStore } from "react";
let version = 0;
const listeners = new Set<() => void>();
const sub = (cb: () => void) => { listeners.add(cb); return () => listeners.delete(cb); };
export class QueryClient { constructor(_o?: unknown) {} }
export const QueryClientProvider = ({ children }: any) => children;
export const useQueryClient = () => ({ invalidateQueries: () => { version++; listeners.forEach((l) => l()); } });
export function useQuery({ queryKey, queryFn, enabled = true }: any) {
  const v = useSyncExternalStore(sub, () => version, () => version);
  const key = JSON.stringify(queryKey);
  const [s, set] = useState<any>({ data: undefined, error: null });
  useEffect(() => {
    if (!enabled) return;
    let live = true;
    queryFn().then((data: any) => live && set({ data, error: null }), (error: any) => live && set({ data: undefined, error }));
    return () => { live = false; };
  }, [key, enabled, v]);
  return { ...s, isError: !!s.error, isPending: enabled && s.data === undefined && !s.error, isLoading: s.data === undefined };
}
export function useMutation({ mutationFn, onSuccess, onError }: any) {
  const [s, set] = useState<any>({ data: undefined, error: null, isPending: false });
  const mutate = (v?: any) => {
    set({ ...s, isPending: true, error: null });
    mutationFn(v).then((data: any) => { set({ data, error: null, isPending: false }); onSuccess?.(data); },
                       (error: any) => { set({ data: undefined, error, isPending: false }); onError?.(error); });
  };
  return { ...s, isError: !!s.error, mutate };
}
