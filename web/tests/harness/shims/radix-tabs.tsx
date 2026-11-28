import { createContext, useContext, useState } from "react";
const Ctx = createContext<any>(null);
export function Root({ defaultValue, children, className }: any) {
  const [v, set] = useState(defaultValue);
  return <Ctx.Provider value={{ v, set }}><div className={className}>{children}</div></Ctx.Provider>;
}
export const List = ({ children, className }: any) => <div role="tablist" className={className}>{children}</div>;
export function Trigger({ value, children, className }: any) {
  const c = useContext(Ctx);
  return <button role="tab" aria-selected={c.v === value} data-state={c.v === value ? "active" : "inactive"} className={className}
    onClick={() => c.set(value)}>{children}</button>;
}
export function Content({ value, children, className }: any) {
  const c = useContext(Ctx);
  return c.v === value ? <div role="tabpanel" className={className}>{children}</div> : null;
}
