"use client";
// One live workflow run per browser tab, shared by the Underwriting and Agent execution workspaces, so a run that
// was started in one keeps streaming while the user looks at the other.
import { useSyncExternalStore } from "react";
import { API_BASE, authHeaders } from "./api";
import { postEventStream } from "./sse";
import { initialLive, reduceEvent, type LiveState } from "./workflow";

let state: LiveState = initialLive();
let abort: AbortController | null = null;
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((l) => l());

export function useLiveRun(): LiveState {
  return useSyncExternalStore((l) => { listeners.add(l); return () => listeners.delete(l); }, () => state, () => state);
}

export async function startLiveRun(body: { task: string; documents: { id: string; text: string }[]; seed?: number }) {
  abort?.abort();
  abort = new AbortController();
  state = initialLive();
  emit();
  try {
    for await (const ev of postEventStream(`${API_BASE}/api/v2/cases?stream=true`, body, authHeaders(), abort.signal)) {
      state = reduceEvent(state, ev as any);
      emit();
    }
  } catch (e: any) {
    if (e?.name !== "AbortError") {
      state = reduceEvent(state, { event: "error", data: { message: e?.message ?? String(e) } });
      emit();
    }
  }
}

/** Fold a status response (after review, cancel or recover) into the live state. */
export function applyStatus(st: any) {
  state = reduceEvent(state, { event: "status", data: st });
  emit();
}

export function stopStreaming() {
  abort?.abort();
}
