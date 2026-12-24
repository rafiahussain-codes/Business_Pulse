import type { Reasons } from "@/lib/report";

/** What took away from, or added to, the amount kept from every 100 sold. Bars share one zero line. */
export function MarginReasons({ reasons }: { reasons: Reasons }) {
  const points = reasons.items.map((item) => item.points);
  const lowest = Math.min(0, ...points);
  const span = Math.max(0, ...points) - lowest || 1;
  const zero = (-lowest / span) * 100;

  return (
    <section className="flex min-w-0 flex-col gap-3.5">
      <h2 className="text-2xl">{reasons.title}</h2>
      <p className="text-muted">{reasons.text}</p>
      <ul>
        {reasons.items.map((item) => {
          const width = (Math.abs(item.points) / span) * 100;
          const lost = item.points < 0;
          return (
            <li key={item.label} className="py-2">
              <div className="flex justify-between gap-3">
                <span>{item.label}</span>
                <b className="tabular-nums">
                  {lost ? "−" : "+"}
                  {Math.abs(item.points).toFixed(1)}
                </b>
              </div>
              <div aria-hidden="true" className="relative h-3">
                <span
                  className={`absolute top-0.5 h-2 rounded ${lost ? "bg-bad" : "bg-good"}`}
                  style={{ left: `${lost ? zero - width : zero}%`, width: `${width}%` }}
                />
                <span className="absolute inset-y-0 w-px bg-ink" style={{ left: `${zero}%` }} />
              </div>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
