import type { ReactNode } from "react";

/** Centres page content and keeps the same side spacing on every section. */
export function Container({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <div className={`mx-auto max-w-[1200px] px-[clamp(16px,4vw,40px)] ${className}`}>{children}</div>;
}
