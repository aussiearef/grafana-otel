export interface ModelOption {
  id: string;
  label: string;
  description: string;
  input_price: number;
  output_price: number;
}

export interface LabConfig {
  prompt: string;
  default_model: string;
  models: ModelOption[];
  pricing: { source: string; verified_on: string };
}

/** `null` means the value was not reported or could not be measured. It never means zero. */
export interface Metrics {
  input_tokens: number | null;
  output_tokens: number | null;
  total_tokens: number | null;
  cached_input_tokens: number | null;
  reasoning_tokens: number | null;
  duration_s: number;
  time_to_first_output_token_s: number | null;
  output_tokens_per_second: number | null;
  estimated_cost_usd: number | null;
}

export interface Evaluation {
  result: "pass" | "fail" | "not_evaluated";
  checks: { id: string; label: string; expected: string; passed: boolean }[];
}

export interface Summary {
  status: "success" | "error" | "cancelled";
  model: string;
  timestamp: string;
  trace_id: string;
  metrics: Metrics;
  evaluation: Evaluation;
  error?: { type: string; message: string };
}

export interface StartEvent {
  model: string;
  timestamp: string;
  trace_id: string;
}

export interface StreamHandlers {
  onStart(event: StartEvent): void;
  onDelta(text: string): void;
  onDone(summary: Summary): void;
}

export class RequestError extends Error {
  /** Measurements for requests that reached OpenAI and failed there. */
  summary?: Summary;
}

export async function fetchConfig(): Promise<LabConfig> {
  const response = await fetch("/api/config");
  if (!response.ok) throw new Error(`Configuration request failed (${response.status})`);
  return response.json();
}

export async function runInference(
  apiKey: string,
  model: string,
  handlers: StreamHandlers,
  signal: AbortSignal,
): Promise<void> {
  const response = await fetch("/api/inference", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ api_key: apiKey, model }),
    cache: "no-store",
    credentials: "omit",
    signal,
  });

  if (!response.ok || !response.body) {
    const body = await response.json().catch(() => null);
    const error = new RequestError(body?.error?.message ?? `The backend returned an error (${response.status}).`);
    if (body?.metrics) error.summary = body;
    throw error;
  }

  let finished = false;
  for await (const { event, data } of readEvents(response.body)) {
    if (event === "start") handlers.onStart(data as StartEvent);
    else if (event === "delta") handlers.onDelta((data as { text: string }).text);
    else if (event === "done") {
      finished = true;
      handlers.onDone(data as Summary);
    }
  }
  if (!finished) throw new RequestError("The connection to the backend closed before the response finished.");
}

export async function* readEvents(stream: ReadableStream<Uint8Array>) {
  const reader = stream.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) return;
    buffer += decoder.decode(value, { stream: true });
    const blocks = buffer.split("\n\n");
    buffer = blocks.pop()!;
    for (const block of blocks) {
      const [eventLine, dataLine] = block.split("\n");
      yield { event: eventLine.slice("event: ".length), data: JSON.parse(dataLine.slice("data: ".length)) as unknown };
    }
  }
}
