import type { Figure, Tone } from "@/lib/report";

export const TONE_TEXT: Record<Tone, string> = { good: "text-good", bad: "text-bad", neutral: "text-muted" };

export function KeyFigures({ figures }: { figures: Figure[] }) {
  return (
    <dl className="grid grid-cols-[repeat(auto-fit,minmax(150px,1fr))] border-y border-line-strong">
      {figures.map((figure) => (
        <div key={figure.label} className="py-[18px] pr-3">
          <dt className="text-muted">{figure.label}</dt>
          <dd className="text-[clamp(22px,2.2vw,34px)] leading-[1.2] font-semibold tracking-[-0.035em] tabular-nums">
            {figure.value}
          </dd>
          <dd className={`font-medium ${TONE_TEXT[figure.tone]}`}>{figure.note}</dd>
        </div>
      ))}
    </dl>
  );
}
