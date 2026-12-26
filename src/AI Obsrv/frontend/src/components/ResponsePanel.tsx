import { Check, CircleAlert, CircleCheck, CircleDashed, CircleSlash, Copy, LoaderCircle, Trash2 } from "lucide-react";
import { type ReactNode, useEffect, useRef, useState } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type { ModelOption } from "../api";
import { formatTimestamp } from "../format";
import type { InferenceState, Phase } from "../useInference";

const STATUS: Record<Phase, { label: string; icon: typeof Check; className: string }> = {
  idle: { label: "Ready", icon: CircleDashed, className: "text-ink-3" },
  waiting: { label: "Waiting for first token", icon: LoaderCircle, className: "text-ember [&_svg]:animate-spin" },
  streaming: { label: "Streaming", icon: LoaderCircle, className: "text-ember [&_svg]:animate-spin" },
  success: { label: "Completed", icon: CircleCheck, className: "text-good" },
  error: { label: "Failed", icon: CircleAlert, className: "text-bad" },
  cancelled: { label: "Stopped", icon: CircleSlash, className: "text-warn" },
};

export function StatusLabel({ phase }: { phase: Phase }) {
  const { label, icon: Icon, className } = STATUS[phase];
  return (
    <span className={`inline-flex items-center gap-2 font-medium ${className}`}>
      <Icon className="size-4.5" aria-hidden /> {label}
    </span>
  );
}

interface Props {
  state: InferenceState;
  models: ModelOption[];
  onClear(): void;
}

export function ResponsePanel({ state, models, onClear }: Props) {
  const { phase, text, start, error } = state;
  const busy = phase === "waiting" || phase === "streaming";
  const scroller = useRef<HTMLDivElement>(null);

  // Follow the text while it streams, unless the reader has scrolled up.
  useEffect(() => {
    const element = scroller.current;
    if (!element || phase !== "streaming") return;
    const distance = element.scrollHeight - element.scrollTop - element.clientHeight;
    if (distance < 120) element.scrollTop = element.scrollHeight;
  }, [text, phase]);

  return (
    <section aria-labelledby="response-title" className="panel flex min-h-[26rem] flex-col lg:min-h-0">
      <div className="flex min-h-15 flex-wrap items-center gap-x-5 gap-y-1 border-b border-line py-2.5 pr-3 pl-5 sm:pl-7">
        <h2 id="response-title" className="text-lg font-semibold">
          Response
        </h2>
        <span role="status" className="flex">
          <StatusLabel phase={phase} />
        </span>
        <div className="ml-auto flex items-center gap-1">
          <CopyButton text={text} disabled={!text || busy} label="Copy response" />
          <button
            type="button"
            className="icon-button"
            onClick={onClear}
            disabled={busy || phase === "idle"}
            aria-label="Clear response"
            title="Clear response"
          >
            <Trash2 className="size-4.5" />
          </button>
        </div>
      </div>

      <div className="relative grow">
        <div
          ref={scroller}
          tabIndex={0}
          role="region"
          aria-label="Response text"
          className="px-5 py-6 sm:px-7 lg:absolute lg:inset-0 lg:overflow-y-auto"
        >
          {phase === "idle" && <Empty />}
          {phase === "waiting" && <Waiting />}
          {text && (
            <div className="answer max-w-[52rem]">
              <Answer text={text} />
            </div>
          )}
          {error && (
            <div role="alert" className="mt-5 flex max-w-[52rem] animate-rise gap-3 rounded-xl border border-bad/40 bg-bad/8 px-4 py-3.5 first:mt-0">
              <CircleAlert className="mt-0.5 size-5 shrink-0 text-bad" aria-hidden />
              <p className="leading-relaxed">{error}</p>
            </div>
          )}
          {phase === "cancelled" && !text && <p className="text-ink-2">The request was stopped before any text arrived.</p>}
        </div>
      </div>

      {start && (
        <dl className="flex flex-wrap gap-x-8 gap-y-2 border-t border-line px-5 py-3.5 text-sm sm:px-7">
          <Detail term="Model">{models.find((m) => m.id === start.model)?.label ?? start.model}</Detail>
          <Detail term="Requested">{formatTimestamp(start.timestamp)}</Detail>
          <Detail term="Trace ID">
            <span className="font-mono text-[0.8125rem] break-all">{start.trace_id}</span>
            <CopyButton text={start.trace_id} label="Copy trace ID" small />
          </Detail>
        </dl>
      )}
    </section>
  );
}

/** Raw HTML in the answer is shown as text, and images are dropped, so nothing external can load. */
export function Answer({ text }: { text: string }) {
  return (
    <Markdown
      remarkPlugins={[remarkGfm]}
      disallowedElements={["img"]}
      components={{
        a: ({ href, children }) => (
          <a href={href} target="_blank" rel="noopener noreferrer nofollow">
            {children}
          </a>
        ),
      }}
    >
      {text}
    </Markdown>
  );
}

function Detail({ term, children }: { term: string; children: ReactNode }) {
  return (
    <div className="flex min-h-6 items-center gap-2">
      <dt className="text-ink-3">{term}</dt>
      <dd className="flex items-center gap-1 text-ink">{children}</dd>
    </div>
  );
}

function CopyButton({ text, label, disabled, small }: { text: string; label: string; disabled?: boolean; small?: boolean }) {
  const [result, setResult] = useState<"copied" | "failed" | null>(null);

  useEffect(() => {
    if (!result) return;
    const timer = setTimeout(() => setResult(null), 1800);
    return () => clearTimeout(timer);
  }, [result]);

  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setResult("copied");
    } catch {
      setResult("failed"); // Browsers block the clipboard on plain HTTP, except on localhost.
    }
  }

  const title = result === "copied" ? "Copied" : result === "failed" ? "Copying was blocked by the browser" : label;
  const size = small ? "size-3.5" : "size-4.5";
  return (
    <button type="button" className={`icon-button ${small ? "size-6!" : ""}`} onClick={copy} disabled={disabled} aria-label={title} title={title}>
      {result === "copied" ? <Check className={`${size} text-good`} /> : result === "failed" ? <CircleAlert className={`${size} text-bad`} /> : <Copy className={size} />}
    </button>
  );
}

function Empty() {
  return (
    <div className="flex h-full min-h-64 flex-col items-center justify-center gap-5 text-center">
      <TokenBars className="opacity-35" />
      <div>
        <p className="text-xl font-medium">Send the prompt to see the answer stream in</p>
        <p className="mx-auto mt-2 max-w-md leading-relaxed text-ink-2">
          Each request also produces metrics, a trace and logs that you can explore in Grafana.
        </p>
      </div>
    </div>
  );
}

function Waiting() {
  const [elapsed, setElapsed] = useState(0);
  useEffect(() => {
    const startedAt = performance.now();
    const timer = setInterval(() => setElapsed((performance.now() - startedAt) / 1000), 100);
    return () => clearInterval(timer);
  }, []);
  return (
    <div className="flex h-full min-h-64 flex-col items-center justify-center gap-6 text-center">
      <TokenBars animated />
      <div>
        <p className="text-xl font-medium">Waiting for the first token</p>
        <p className="mt-1.5 text-ink-2 tabular-nums" aria-hidden>
          {elapsed.toFixed(1)} s
        </p>
      </div>
    </div>
  );
}

const BAR_HEIGHTS = [1, 2.1, 3.4, 2.4, 4, 2.8, 3.6, 1.8, 2.6, 1.2];

function TokenBars({ animated, className = "" }: { animated?: boolean; className?: string }) {
  return (
    <div className={`flex h-16 items-center gap-1.5 ${className}`} aria-hidden>
      {BAR_HEIGHTS.map((height, index) => (
        <span
          key={index}
          className={`w-2 rounded-full bg-ember ${animated ? "animate-token" : ""}`}
          style={{ height: `${height}rem`, animationDelay: `${index * 0.11}s` }}
        />
      ))}
    </div>
  );
}
