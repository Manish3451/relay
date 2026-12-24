// The last breadcrumb ("Agents / Front desk"): a detail page names itself with useCrumb("Front desk").
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";

type Crumb = { label: string; set: (label: string) => void };
const CrumbContext = createContext<Crumb>({ label: "", set: () => {} });

export function CrumbProvider({ children }: { children: ReactNode }) {
  const [label, set] = useState("");
  return <CrumbContext.Provider value={{ label, set }}>{children}</CrumbContext.Provider>;
}

export function useCrumb(label: string | undefined): void {
  const { set } = useContext(CrumbContext);
  useEffect(() => {
    set(label ?? "");
    return () => set("");
  }, [label, set]);
}

export function useCrumbLabel(): string {
  return useContext(CrumbContext).label;
}
