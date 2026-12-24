import type { ComponentProps } from "react";

const VARIANTS = {
  primary: "bg-brand text-white hover:bg-brand-dark hover:text-white",
  soft: "bg-tint text-ink hover:bg-line",
  outline: "bg-white text-ink ring-1 ring-inset ring-field hover:bg-tint",
  white: "bg-white text-ink hover:bg-tint",
} as const;

export type ButtonVariant = keyof typeof VARIANTS;

/** Shared look for buttons and for links that act as buttons. */
export function buttonClass(variant: ButtonVariant = "primary", extra = ""): string {
  return `inline-block min-h-[46px] rounded-[10px] px-[18px] py-2.5 text-center text-base font-medium transition-colors ${VARIANTS[variant]} ${extra}`;
}

type ButtonProps = ComponentProps<"button"> & { variant?: ButtonVariant };

export function Button({ variant = "primary", className = "", type = "button", ...props }: ButtonProps) {
  return <button type={type} className={buttonClass(variant, className)} {...props} />;
}

type ToggleButtonProps = ComponentProps<"button"> & { selected: boolean; idle?: ButtonVariant };

/** One option of a group: purple while it is selected. */
export function ToggleButton({ selected, idle = "soft", ...props }: ToggleButtonProps) {
  return <Button variant={selected ? "primary" : idle} aria-pressed={selected} {...props} />;
}
