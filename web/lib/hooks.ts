"use client";
import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "next/navigation";
import { api } from "./api";

export const useConfig = () => useQuery({ queryKey: ["config"], queryFn: api.config, staleTime: 60_000 });
export const useMe = () => useQuery({ queryKey: ["me"], queryFn: api.me, retry: false });
export const useReports = (f: { state?: string; case_id?: string } = {}) =>
  useQuery({ queryKey: ["reports", f], queryFn: () => api.reports({ limit: 200, ...f }) });
export const useReport = (id: string | null | undefined) =>
  useQuery({ queryKey: ["report", id], queryFn: () => api.report(id!), enabled: !!id });

/** The report chosen with ?r=<report_id>, else the most recent one. */
export function useSelectedReport() {
  const params = useSearchParams();
  const list = useReports();
  const id = params.get("r") ?? list.data?.[0]?.report_id ?? null;
  const report = useReport(id);
  return { list, id, report };
}
