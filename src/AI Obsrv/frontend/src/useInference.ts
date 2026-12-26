import { useCallback, useRef, useState } from "react";
import { RequestError, runInference, type StartEvent, type Summary } from "./api";

export type Phase = "idle" | "waiting" | "streaming" | "success" | "error" | "cancelled";

export interface InferenceState {
  phase: Phase;
  text: string;
  start: StartEvent | null;
  summary: Summary | null;
  error: string | null;
}

const IDLE: InferenceState = { phase: "idle", text: "", start: null, summary: null, error: null };

export function useInference() {
  const [state, setState] = useState<InferenceState>(IDLE);
  const controller = useRef<AbortController | null>(null);

  const run = useCallback(async (apiKey: string, model: string) => {
    const current = new AbortController();
    controller.current = current;
    setState({ ...IDLE, phase: "waiting" });
    try {
      await runInference(
        apiKey,
        model,
        {
          onStart: (start) => setState((s) => ({ ...s, start })),
          onDelta: (text) => setState((s) => ({ ...s, phase: "streaming", text: s.text + text })),
          onDone: (summary) =>
            setState((s) => ({ ...s, phase: summary.status, summary, error: summary.error?.message ?? null })),
        },
        current.signal,
      );
    } catch (error) {
      if (current.signal.aborted) {
        setState((s) => ({ ...s, phase: "cancelled" }));
        return;
      }
      const known = error instanceof RequestError ? error : null;
      setState((s) => ({
        ...s,
        phase: "error",
        error: known?.message ?? "The lab backend could not be reached. Check that the container is running.",
        summary: known?.summary ?? null,
        start: s.start ?? known?.summary ?? null,
      }));
    }
  }, []);

  const stop = useCallback(() => controller.current?.abort(), []);
  const clear = useCallback(() => setState(IDLE), []);
  return { state, run, stop, clear };
}
