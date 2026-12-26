import { ChevronDown, ExternalLink, Eye, EyeOff, Lock, ShieldCheck, Sparkles, Square, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { LabConfig } from "../api";
import { formatPrice } from "../format";
import type { Phase } from "../useInference";

interface Props {
  config: LabConfig | null;
  phase: Phase;
  onRun(apiKey: string, model: string): void;
  onStop(): void;
}

export function RequestPanel({ config, phase, onRun, onStop }: Props) {
  // The key lives only in this component's state. It is never written to browser storage.
  const [apiKey, setApiKey] = useState("");
  const [visible, setVisible] = useState(false);
  const [model, setModel] = useState("");
  const [keyError, setKeyError] = useState<string | null>(null);
  const keyInput = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (config) setModel(config.default_model);
  }, [config]);

  const busy = phase === "waiting" || phase === "streaming";
  const selected = config?.models.find((option) => option.id === model);

  function submit() {
    if (busy || !config) return;
    const key = apiKey.trim();
    const problem = !key
      ? "Enter your OpenAI API key first."
      : !/^sk-[\w-]{17,}$/.test(key)
        ? "This does not look like an OpenAI API key. Keys start with sk-."
        : null;
    setKeyError(problem);
    if (problem) keyInput.current?.focus();
    else onRun(key, model);
  }

  function clearKey() {
    setApiKey("");
    setVisible(false);
    setKeyError(null);
    keyInput.current?.focus();
  }

  return (
    <section aria-label="Request" className="panel flex flex-col gap-5 p-5 sm:p-6">
      <div>
        <div className="mb-2 flex items-baseline justify-between gap-3">
          <label htmlFor="api-key" className="font-medium">
            OpenAI API key
          </label>
          <a
            href="https://platform.openai.com/api-keys"
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1 text-sm text-ember hover:underline"
          >
            Get a key <ExternalLink className="size-3.5" aria-hidden />
          </a>
        </div>
        <div className="relative">
          <input
            ref={keyInput}
            id="api-key"
            type={visible ? "text" : "password"}
            value={apiKey}
            onChange={(event) => {
              setApiKey(event.target.value);
              setKeyError(null);
            }}
            onKeyDown={(event) => event.key === "Enter" && submit()}
            placeholder="sk-…"
            autoComplete="off"
            autoCapitalize="off"
            autoCorrect="off"
            spellCheck={false}
            data-1p-ignore
            data-lpignore="true"
            aria-invalid={keyError !== null}
            aria-describedby={keyError ? "key-error key-security" : "key-security"}
            className="field pr-21 pl-3.5 font-mono text-[0.9375rem] placeholder:text-ink-3 aria-invalid:border-bad"
          />
          <div className="absolute inset-y-0 right-1.5 flex items-center">
            <button
              type="button"
              className="icon-button"
              onClick={() => setVisible(!visible)}
              aria-label={visible ? "Hide key" : "Show key"}
              title={visible ? "Hide key" : "Show key"}
            >
              {visible ? <EyeOff className="size-4.5" /> : <Eye className="size-4.5" />}
            </button>
            <button
              type="button"
              className="icon-button"
              onClick={clearKey}
              disabled={!apiKey}
              aria-label="Clear key"
              title="Clear key"
            >
              <X className="size-4.5" />
            </button>
          </div>
        </div>
        {keyError && (
          <p id="key-error" role="alert" className="mt-2 text-sm text-bad">
            {keyError}
          </p>
        )}
        <p id="key-security" className="mt-3 flex gap-2.5 text-sm leading-relaxed text-ink-2">
          <ShieldCheck className="mt-0.5 size-4.5 shrink-0 text-good" aria-hidden />
          <span>
            The lab backend uses your key for this request only and never stores it. Use a dedicated project key with a
            low budget.
          </span>
        </p>
      </div>

      <div>
        <label htmlFor="model" className="mb-2 block font-medium">
          Model
        </label>
        <div className="relative">
          <select
            id="model"
            value={model}
            onChange={(event) => setModel(event.target.value)}
            disabled={!config || busy}
            className="field appearance-none pr-10 pl-3.5 disabled:opacity-60"
          >
            {config?.models.map((option) => (
              <option key={option.id} value={option.id}>
                {option.label} ({option.description.toLowerCase()})
              </option>
            ))}
          </select>
          <ChevronDown
            className="pointer-events-none absolute top-1/2 right-3.5 size-4.5 -translate-y-1/2 text-ink-2"
            aria-hidden
          />
        </div>
        {selected && (
          <p className="mt-2 text-sm text-ink-2">
            {formatPrice(selected.input_price)} input and {formatPrice(selected.output_price)} output per 1M tokens
          </p>
        )}
      </div>

      <div className="flex grow flex-col">
        <h2 className="mb-2 flex items-center justify-between gap-3 font-medium">
          Prompt
          <span className="inline-flex items-center gap-1.5 text-sm font-normal text-ink-3">
            <Lock className="size-3.5" aria-hidden /> Fixed by the backend
          </span>
        </h2>
        <blockquote className="grow rounded-r-lg border-l-2 border-ember bg-well px-4 py-3.5 text-[0.9375rem] leading-relaxed text-ink-2">
          {config?.prompt ?? "Loading…"}
        </blockquote>
      </div>

      {busy ? (
        <button
          type="button"
          onClick={onStop}
          className="flex h-13 items-center justify-center gap-2.5 rounded-xl border border-line-strong bg-raised text-[1.0625rem] font-semibold transition-colors hover:border-ink-3"
        >
          <Square className="size-4 fill-current" aria-hidden /> Stop
        </button>
      ) : (
        <button
          type="button"
          onClick={submit}
          disabled={!config}
          className="flex h-13 items-center justify-center gap-2.5 rounded-xl bg-linear-to-b from-[#ffa04d] to-[#f97a1f] text-[1.0625rem] font-semibold text-[#1d0e02] shadow-[0_0.75rem_2rem_-0.75rem_rgb(255_138_51/0.55)] transition hover:brightness-108 active:translate-y-px disabled:opacity-50"
        >
          <Sparkles className="size-5" aria-hidden /> Generate AI Response
        </button>
      )}
    </section>
  );
}
