import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { readEvents } from "../src/api";
import { App } from "../src/App";
import { Answer } from "../src/components/ResponsePanel";
import { formatSeconds, formatUsd } from "../src/format";

const KEY = "sk-test-0123456789abcdefghij";
const CONFIG = {
  prompt: "The fixed prompt.",
  default_model: "gpt-6-luna",
  models: [
    { id: "gpt-6-luna", label: "GPT-6 Luna", description: "Most economical", input_price: 0.1, output_price: 0.5 },
    { id: "gpt-5.4-mini", label: "GPT-5.4 mini", description: "Compact", input_price: 0.75, output_price: 4.5 },
  ],
  pricing: { source: "https://example.com/pricing", verified_on: "2026-12-26" },
};
const START = { model: "gpt-6-luna", timestamp: "2026-12-26T00:00:00.000Z", trace_id: "a".repeat(32) };
const METRICS = {
  input_tokens: 92, output_tokens: 312, total_tokens: 404, cached_input_tokens: 0, reasoning_tokens: null,
  duration_s: 2.5, time_to_first_output_token_s: 0.5, output_tokens_per_second: 107.5, estimated_cost_usd: 0.0001652,
};
const DONE = {
  ...START, status: "success", metrics: METRICS,
  evaluation: { result: "pass", checks: [{ id: "discount", label: "Discount amount", expected: "$170", passed: true }] },
};

const sse = (events: [string, unknown][]) => events.map(([e, d]) => `event: ${e}\ndata: ${JSON.stringify(d)}\n\n`).join("");
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

let inference: () => Promise<Response>;
const fetchMock = vi.fn((url: string, _init?: RequestInit) => (url === "/api/config" ? Promise.resolve(json(CONFIG)) : inference()));

beforeEach(() => {
  vi.stubGlobal("fetch", fetchMock);
  fetchMock.mockClear();
});
afterEach(cleanup);

async function generate(key = KEY) {
  const user = userEvent.setup();
  render(<App />);
  await screen.findByText("The fixed prompt.");
  if (key) await user.type(screen.getByLabelText("OpenAI API key"), key);
  await user.click(screen.getByRole("button", { name: "Generate AI Response" }));
  return user;
}

test("streams the answer, shows measurements and sends only the key and model", async () => {
  inference = async () => new Response(sse([["start", START], ["delta", { text: "Hello **there** " }], ["delta", { text: "friend" }], ["done", DONE]]));
  const user = await generate();
  expect(await screen.findByText("there")).toBeTruthy();
  expect(within(screen.getByRole("status")).getByText("Completed")).toBeTruthy();
  for (const value of ["404", "92", "312", "2.50 s", "500 ms", "107.5 tokens/s", "$0.000165", "Passed"]) {
    expect(screen.getByText(value)).toBeTruthy();
  }
  // Zero and unavailable are different.
  expect(screen.getByText("of which cached").closest("div")!.textContent).toContain("0");
  expect(screen.getByText("of which reasoning").closest("div")!.textContent).toContain("Not available");

  const [url, init] = fetchMock.mock.calls.find(([u]) => u !== "/api/config")!;
  expect(url).toBe("/api/inference");
  expect(JSON.parse(init!.body as string)).toEqual({ api_key: KEY, model: "gpt-6-luna" });
  expect(localStorage.length + sessionStorage.length + document.cookie.length).toBe(0);

  await user.click(screen.getByRole("button", { name: "Clear response" }));
  expect(screen.queryByText("404")).toBeNull();
});

test("does not send a missing or malformed key", async () => {
  await generate("");
  expect(screen.getByRole("alert").textContent).toContain("Enter your OpenAI API key");
  cleanup();
  await generate("hello");
  expect(screen.getByRole("alert").textContent).toContain("does not look like");
  expect(fetchMock.mock.calls.every(([url]) => url === "/api/config")).toBe(true);
});

test("shows and hides the key, and clears it", async () => {
  const user = userEvent.setup();
  render(<App />);
  const input = screen.getByLabelText<HTMLInputElement>("OpenAI API key");
  await user.type(input, KEY);
  expect(input.type).toBe("password");
  await user.click(screen.getByRole("button", { name: "Show key" }));
  expect(input.type).toBe("text");
  await user.click(screen.getByRole("button", { name: "Clear key" }));
  expect([input.value, input.type]).toEqual(["", "password"]);
});

test("explains API errors, network failures and truncated streams", async () => {
  inference = async () => json({ ...DONE, status: "error", error: { type: "x", message: "OpenAI rejected this API key." } }, 401);
  await generate();
  expect((await screen.findByRole("alert")).textContent).toContain("OpenAI rejected this API key.");
  cleanup();

  inference = () => Promise.reject(new TypeError("Failed to fetch"));
  await generate();
  expect((await screen.findByRole("alert")).textContent).toContain("could not be reached");
  cleanup();

  inference = async () => new Response(sse([["start", START], ["delta", { text: "partial" }]]));
  await generate();
  expect((await screen.findByRole("alert")).textContent).toContain("closed before the response finished");
  expect(screen.getByText("partial")).toBeTruthy();
});

test("stops a running request", async () => {
  inference = () =>
    new Promise((_, reject) => {
      const signal = fetchMock.mock.calls.at(-1)![1]!.signal!;
      signal.addEventListener("abort", () => reject(signal.reason));
    });
  const user = await generate();
  await user.click(await screen.findByRole("button", { name: "Stop" }));
  await waitFor(() => expect(within(screen.getByRole("status")).getByText("Stopped")).toBeTruthy());
});

test("renders Markdown without HTML, images or script links", () => {
  const { container } = render(
    <Answer text={'<img src=x onerror=alert(1)><script>alert(1)</script>\n\n![x](https://evil.test/a.png) [link](javascript:alert(1))\n\n| a |\n| - |\n| $1,700 |'} />,
  );
  expect(container.querySelector("img, script")).toBeNull();
  expect(container.querySelector("a")!.getAttribute("href")).toBe("");
  expect(container.querySelector("td")!.textContent).toBe("$1,700");
});

test("parses events split across network chunks", async () => {
  const bytes = new TextEncoder().encode(sse([["delta", { text: "£1 café" }], ["done", { ok: true }]]));
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const byte of bytes) controller.enqueue(Uint8Array.of(byte));
      controller.close();
    },
  });
  const events = [];
  for await (const item of readEvents(stream)) events.push(item);
  expect(events).toEqual([{ event: "delta", data: { text: "£1 café" } }, { event: "done", data: { ok: true } }]);
});

test("formats small numbers readably", () => {
  expect([formatUsd(0.0001652), formatUsd(0.0321), formatUsd(1.5), formatUsd(0)]).toEqual(["$0.000165", "$0.0321", "$1.50", "$0"]);
  expect([formatSeconds(0.4213), formatSeconds(3.456)]).toEqual(["421 ms", "3.46 s"]);
});
