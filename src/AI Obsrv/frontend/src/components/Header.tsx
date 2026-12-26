import { ArrowRight } from "lucide-react";

const SIGNALS = [
  ["Prometheus", "metrics"],
  ["Mimir", "metrics"],
  ["Tempo", "traces"],
  ["Loki", "logs"],
];

export function Header() {
  return (
    <header className="flex flex-wrap items-center justify-between gap-x-10 gap-y-5">
      <div className="flex items-center gap-4">
        <img src="/favicon.svg" alt="" className="size-13 shrink-0" />
        <div>
          <h1 className="text-[1.75rem] leading-tight font-semibold tracking-tight sm:text-[2.125rem]">
            AI Observability Lab
          </h1>
          <p className="mt-0.5 text-ink-2 sm:text-[1.0625rem]">
            Explore the performance, economics and reliability of large language models.
          </p>
        </div>
      </div>

      <div className="hidden items-center gap-3 text-sm xl:flex" aria-label="Where this lab sends its telemetry">
        <span className="font-mono text-ink">ai-observability</span>
        <Hop label="OTLP" />
        <span className="font-medium text-ember">Grafana Alloy</span>
        <Hop />
        <ul className="grid grid-cols-[auto_auto] gap-x-5 gap-y-0.5">
          {SIGNALS.map(([name, signal]) => (
            <li key={name}>
              <span className="text-ink">{name}</span> <span className="text-ink-3">{signal}</span>
            </li>
          ))}
        </ul>
      </div>
    </header>
  );
}

function Hop({ label }: { label?: string }) {
  return (
    <span className="flex items-center gap-1.5 text-ink-3">
      {label && <span className="text-xs">{label}</span>}
      <ArrowRight className="size-4" aria-hidden />
    </span>
  );
}
