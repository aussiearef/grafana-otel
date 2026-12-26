import { Check, CircleCheck, CircleDashed, CircleX, Coins, Gauge, Layers, ListChecks, type LucideIcon, X } from "lucide-react";
import type { ReactNode } from "react";
import type { Evaluation, LabConfig, Metrics } from "../api";
import { formatCount, formatSeconds, formatUsd } from "../format";
import type { InferenceState } from "../useInference";
import { StatusLabel } from "./ResponsePanel";

interface Props {
  state: InferenceState;
  pricing: LabConfig["pricing"] | null;
}

export function Measurements({ state, pricing }: Props) {
  const metrics = state.summary?.metrics ?? null;
  return (
    <section aria-labelledby="measurements-title" className="lg:col-span-2">
      <div className="mt-1 mb-3 flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
        <h2 id="measurements-title" className="text-lg font-semibold">
          Measurements for this request
        </h2>
        <p className="text-sm text-ink-2">Token counts are reported by OpenAI. Timings are measured by the lab backend.</p>
      </div>
      <div className="grid gap-5 md:grid-cols-2 2xl:grid-cols-[1.35fr_1.25fr_0.95fr_1.1fr]">
        <Performance metrics={metrics} />
        <Tokens metrics={metrics} />
        <Economics metrics={metrics} pricing={pricing} />
        <Reliability state={state} />
      </div>
    </section>
  );
}

function Card({ title, icon: Icon, children }: { title: string; icon: LucideIcon; children: ReactNode }) {
  return (
    <article className="panel flex flex-col p-5">
      <h3 className="mb-3 flex items-center gap-2.5 font-medium text-ink-2">
        <Icon className="size-4.5 text-ember" aria-hidden /> {title}
      </h3>
      {children}
    </article>
  );
}

/** Shows "—" before a request and "Not available" when a finished request has no such value. */
function show<T>(metrics: Metrics | null, value: T | null | undefined, format: (value: T) => string): ReactNode {
  if (!metrics) return <span className="text-ink-3">—</span>;
  if (value === null || value === undefined) return <span className="text-[0.9375rem] font-normal text-ink-3">Not available</span>;
  return format(value);
}

function Headline({ label, children }: { label: string; children: ReactNode }) {
  return (
    <dl>
      <dt className="text-sm text-ink-2">{label}</dt>
      <dd className="mt-0.5 flex h-12 items-center text-[2.5rem] font-semibold tracking-tight">{children}</dd>
    </dl>
  );
}

function Row({ label, swatch, children }: { label: string; swatch?: string; children: ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-4 border-t border-line py-1.5">
      <dt className="flex items-center gap-2.5 text-[0.9375rem] text-ink-2">
        {swatch && <span className={`size-2.5 rounded-[3px] ${swatch}`} aria-hidden />}
        {label}
      </dt>
      <dd className="font-medium tabular-nums">{children}</dd>
    </div>
  );
}

interface Segment {
  label: string;
  value: number;
  className: string;
}

function SegmentBar({ segments, label }: { segments: Segment[] | null; label: string }) {
  const visible = segments?.filter((segment) => segment.value > 0) ?? [];
  if (visible.length === 0) return <div className="mt-3 mb-3.5 h-3 rounded bg-raised" aria-hidden />;
  return (
    <div role="img" aria-label={label} className="mt-3 mb-3.5 flex h-3 gap-0.5">
      {visible.map((segment) => (
        <span
          key={segment.label}
          title={segment.label}
          className={`min-w-1 origin-left animate-rise first:rounded-l last:rounded-r ${segment.className}`}
          style={{ flexGrow: segment.value, flexBasis: 0 }}
        />
      ))}
    </div>
  );
}

function Performance({ metrics }: { metrics: Metrics | null }) {
  const first = metrics?.time_to_first_output_token_s ?? null;
  const segments =
    metrics && first !== null
      ? [
          { label: `Before first token: ${formatSeconds(first)}`, value: first, className: "bg-mark-wait" },
          {
            label: `Generating: ${formatSeconds(metrics.duration_s - first)}`,
            value: metrics.duration_s - first,
            className: "bg-mark-output",
          },
        ]
      : null;
  return (
    <Card title="Performance" icon={Gauge}>
      <Headline label="End-to-end duration">{show(metrics, metrics?.duration_s, formatSeconds)}</Headline>
      <SegmentBar segments={segments} label={segments?.map((s) => s.label).join(", ") ?? ""} />
      <dl>
        <Row label="Time to first output token" swatch="bg-mark-wait">
          {show(metrics, first, formatSeconds)}
        </Row>
        <Row label="Generating output" swatch="bg-mark-output">
          {show(metrics, metrics && first !== null ? metrics.duration_s - first : null, formatSeconds)}
        </Row>
        <Row label="Output throughput">
          {show(metrics, metrics?.output_tokens_per_second, (value) => `${value.toFixed(1)} tokens/s`)}
        </Row>
      </dl>
    </Card>
  );
}

function Tokens({ metrics }: { metrics: Metrics | null }) {
  const reasoning = metrics?.reasoning_tokens ?? 0;
  const segments =
    metrics && metrics.input_tokens !== null && metrics.output_tokens !== null
      ? [
          { label: `Input: ${formatCount(metrics.input_tokens)}`, value: metrics.input_tokens, className: "bg-mark-input" },
          {
            label: `Output: ${formatCount(metrics.output_tokens - reasoning)} visible`,
            value: metrics.output_tokens - reasoning,
            className: "bg-mark-output",
          },
          { label: `Reasoning: ${formatCount(reasoning)}`, value: reasoning, className: "bg-mark-reasoning" },
        ]
      : null;
  return (
    <Card title="Tokens" icon={Layers}>
      <Headline label="Total tokens">{show(metrics, metrics?.total_tokens, formatCount)}</Headline>
      <SegmentBar segments={segments} label={segments?.map((s) => s.label).join(", ") ?? ""} />
      <dl>
        <Row label="Input" swatch="bg-mark-input">
          {show(metrics, metrics?.input_tokens, formatCount)}
        </Row>
        <Row label="of which cached" swatch="bg-transparent">{show(metrics, metrics?.cached_input_tokens, formatCount)}</Row>
        <Row label="Output" swatch="bg-mark-output">
          {show(metrics, metrics?.output_tokens, formatCount)}
        </Row>
        <Row label="of which reasoning" swatch="bg-mark-reasoning">
          {show(metrics, metrics?.reasoning_tokens, formatCount)}
        </Row>
      </dl>
    </Card>
  );
}

function Economics({ metrics, pricing }: { metrics: Metrics | null; pricing: Props["pricing"] }) {
  const cost = metrics?.estimated_cost_usd;
  return (
    <Card title="Economics" icon={Coins}>
      <Headline label="Estimated cost (USD)">{show(metrics, cost, formatUsd)}</Headline>
      <dl className="mt-3">
        <Row label="Per 1,000 requests like this">{show(metrics, cost, (value) => formatUsd(value * 1000))}</Row>
      </dl>
      <p className="border-t border-line pt-3 text-sm leading-relaxed text-ink-2">
        An estimate, not a bill. It multiplies reported tokens by{" "}
        <a
          href={pricing?.source}
          target="_blank"
          rel="noopener noreferrer"
          className="text-ember hover:underline"
        >
          list prices
        </a>
        {pricing && (
          <>
            {" "}
            checked on <span className="whitespace-nowrap">{pricing.verified_on}</span>
          </>
        )}
        .
      </p>
    </Card>
  );
}

const RESULTS: Record<Evaluation["result"], { label: string; icon: LucideIcon; className: string }> = {
  pass: { label: "Passed", icon: CircleCheck, className: "text-good" },
  fail: { label: "Failed", icon: CircleX, className: "text-bad" },
  not_evaluated: { label: "Not evaluated", icon: CircleDashed, className: "text-ink-3" },
};

const EXPECTED = [
  { id: "original_total", label: "Original total", expected: "$1,700" },
  { id: "discount", label: "Discount amount", expected: "$170" },
  { id: "final_amount", label: "Final amount payable", expected: "$1,530" },
];

function Reliability({ state }: { state: InferenceState }) {
  const evaluation = state.summary?.evaluation;
  const { label, icon: Icon, className } = RESULTS[evaluation?.result ?? "not_evaluated"];
  const checks = evaluation?.checks.length ? evaluation.checks : EXPECTED;
  return (
    <Card title="Reliability" icon={ListChecks}>
      <dl>
        <dt className="text-sm text-ink-2">Response evaluation</dt>
        <dd className={`mt-0.5 flex h-12 items-center gap-2.5 text-[1.75rem] font-semibold tracking-tight ${className}`}>
          <Icon className="size-7" aria-hidden /> {label}
        </dd>
      </dl>
      <dl className="mt-3">
        {checks.map((check) => (
          <Row key={check.id} label={check.label}>
            <span className="flex items-center gap-2">
              {check.expected}
              {"passed" in check &&
                (check.passed ? (
                  <Check className="size-4.5 text-good" aria-label="found" />
                ) : (
                  <X className="size-4.5 text-bad" aria-label="not found" />
                ))}
            </span>
          </Row>
        ))}
        <Row label="Request status">
          <StatusLabel phase={state.phase} />
        </Row>
      </dl>
    </Card>
  );
}
