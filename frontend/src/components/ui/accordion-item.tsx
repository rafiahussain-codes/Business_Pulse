import type { ReactNode } from "react";

type AccordionItemProps = {
  title: string;
  open: boolean;
  onToggle: () => void;
  children: ReactNode;
  className?: string;
};

export function AccordionItem({ title, open, onToggle, children, className = "" }: AccordionItemProps) {
  return (
    <div className={`border-t ${className}`}>
      <button
        type="button"
        onClick={onToggle}
        aria-expanded={open}
        className="flex min-h-[46px] w-full justify-between gap-4 rounded py-4 text-left text-[19px] font-medium"
      >
        <span>{title}</span>
        <span aria-hidden="true">{open ? "–" : "+"}</span>
      </button>
      {open && <div className="pb-5">{children}</div>}
    </div>
  );
}
