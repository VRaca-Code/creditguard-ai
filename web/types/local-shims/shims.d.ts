// LOCAL TYPE-CHECK ONLY (tsconfig.local.json). The build environment could not install React's, Next's or the UI
// libraries' type packages, so these declarations stand in for them. They type the hooks this app uses and leave
// library components loosely typed. The real check is `npm run typecheck` (tsconfig.json) where packages install.
declare namespace React {
  type ReactNode = any;
  type HTMLAttributes<T = any> = { className?: string; children?: ReactNode; [k: string]: any };
  type ButtonHTMLAttributes<T = any> = HTMLAttributes<T>;
  type InputHTMLAttributes<T = any> = HTMLAttributes<T>;
  type TextareaHTMLAttributes<T = any> = HTMLAttributes<T>;
  type SelectHTMLAttributes<T = any> = HTMLAttributes<T>;
  type LabelHTMLAttributes<T = any> = HTMLAttributes<T>;
  type TableHTMLAttributes<T = any> = HTMLAttributes<T>;
  type ThHTMLAttributes<T = any> = HTMLAttributes<T>;
  type TdHTMLAttributes<T = any> = HTMLAttributes<T>;
  type ComponentProps<T = any> = { className?: string; [k: string]: any };
}
declare namespace JSX {
  interface Element {}
  interface IntrinsicElements { [tag: string]: any }
  interface ElementChildrenAttribute { children: {} }
}
declare module "react" {
  export type ReactNode = React.ReactNode;
  export type HTMLAttributes<T = any> = React.HTMLAttributes<T>;
  export type ButtonHTMLAttributes<T = any> = React.HTMLAttributes<T>;
  export type InputHTMLAttributes<T = any> = React.HTMLAttributes<T>;
  export type TextareaHTMLAttributes<T = any> = React.HTMLAttributes<T>;
  export type SelectHTMLAttributes<T = any> = React.HTMLAttributes<T>;
  export type LabelHTMLAttributes<T = any> = React.HTMLAttributes<T>;
  export type TableHTMLAttributes<T = any> = React.HTMLAttributes<T>;
  export type ThHTMLAttributes<T = any> = React.HTMLAttributes<T>;
  export type TdHTMLAttributes<T = any> = React.HTMLAttributes<T>;
  export type ComponentProps<T = any> = React.ComponentProps<T>;
  export function useState<T>(init: T | (() => T)): [T, (v: T | ((prev: T) => T)) => void];
  export function useState<T = undefined>(): [T | undefined, (v: T | undefined) => void];
  export function useEffect(fn: () => void | (() => void), deps?: unknown[]): void;
  export function useMemo<T>(fn: () => T, deps: unknown[]): T;
  export function useRef<T>(init: T | null): { current: T | null };
  export function useSyncExternalStore<T>(sub: (cb: () => void) => () => void, get: () => T, server?: () => T): T;
  export const Suspense: any;
}
declare module "next" { export type Metadata = Record<string, unknown>; export type NextConfig = Record<string, unknown> }
declare module "next/link" { const Link: any; export default Link }
declare module "next/navigation" {
  export function useRouter(): { push(href: string): void; replace(href: string): void };
  export function usePathname(): string;
  export function useSearchParams(): { get(k: string): string | null };
  export function useParams<T>(): T;
  export function redirect(href: string): never;
}
declare module "@tanstack/react-query" {
  export interface Q<T> { data: T | undefined; error: unknown; isError: boolean; isPending: boolean; isLoading: boolean }
  export interface M<T> extends Q<T> { mutate(v?: unknown): void }
  export function useQuery<T>(o: { queryKey: unknown[]; queryFn: () => Promise<T>; enabled?: boolean; staleTime?: number; retry?: any }): Q<T>;
  export function useMutation<T>(o: { mutationFn: (v?: any) => Promise<T>; onSuccess?: (v: T) => void; onError?: (e: Error) => void }): M<T>;
  export function useQueryClient(): { invalidateQueries(f?: unknown): void };
  export class QueryClient { constructor(o?: unknown) }
  export const QueryClientProvider: any;
}
declare module "@xyflow/react" {
  export type Node = { id: string; position: { x: number; y: number }; data: unknown; [k: string]: any };
  export type Edge = { id: string; source: string; target: string; [k: string]: any };
  export const ReactFlow: any, Background: any, Controls: any;
  export const MarkerType: { ArrowClosed: string };
}
declare module "recharts" {
  export const Bar: any, BarChart: any, CartesianGrid: any, Legend: any, ReferenceLine: any, ResponsiveContainer: any,
    Tooltip: any, XAxis: any, YAxis: any;
}
declare module "lucide-react" {
  export type LucideIcon = any;
  export const Activity: any, Ban: any, BookCheck: any, ClipboardCheck: any, Download: any, FileSearch: any, FileText: any,
    FolderKanban: any, Gauge: any, LayoutDashboard: any, ListChecks: any, LogOut: any, Play: any, PlayCircle: any,
    RotateCcw: any, ScrollText: any, Search: any, Settings: any, ShieldHalf: any, ShieldQuestion: any, Upload: any;
}
declare module "@radix-ui/react-slot" { export const Slot: any }
declare module "@radix-ui/react-tabs" { export const Root: any, List: any, Trigger: any, Content: any }
declare module "pdfjs-dist" {
  export const GlobalWorkerOptions: { workerSrc: string };
  export function getDocument(o: { data: Uint8Array }): { promise: Promise<any> };
}
declare module "class-variance-authority" {
  export type VariantProps<T> = { [k: string]: any };
  export function cva(base: string, cfg?: unknown): (o?: Record<string, unknown>) => string;
}
declare module "*.css";
declare module "node:test" { export const test: (name: string, fn: () => void | Promise<void>) => void }
declare module "node:assert/strict" { const a: any; export default a }
declare module "node:fs" { export function readFileSync(p: string | URL, e: string): string }
declare const process: { env: Record<string, string | undefined> };
