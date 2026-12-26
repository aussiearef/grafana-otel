import { useEffect, useState } from "react";
import { fetchConfig, type LabConfig } from "./api";
import { Header } from "./components/Header";
import { Measurements } from "./components/Measurements";
import { RequestPanel } from "./components/RequestPanel";
import { ResponsePanel } from "./components/ResponsePanel";
import { useInference } from "./useInference";

export function App() {
  const [config, setConfig] = useState<LabConfig | null>(null);
  const [configFailed, setConfigFailed] = useState(false);
  const { state, run, stop, clear } = useInference();

  useEffect(() => {
    fetchConfig().then(setConfig, () => setConfigFailed(true));
  }, []);

  return (
    <div className="mx-auto max-w-[122rem] px-4 py-6 sm:px-8 lg:px-10">
      <Header />
      {configFailed && (
        <p role="alert" className="panel mt-6 px-5 py-4 text-bad">
          The lab backend could not be reached. Check that the container is running, then reload this page.
        </p>
      )}
      <main className="mt-5 grid gap-5 lg:grid-cols-[minmax(22rem,27rem)_minmax(0,1fr)] 2xl:grid-cols-[34rem_minmax(0,1fr)]">
        <RequestPanel config={config} phase={state.phase} onRun={run} onStop={stop} />
        <ResponsePanel state={state} models={config?.models ?? []} onClear={clear} />
        <Measurements state={state} pricing={config?.pricing ?? null} />
      </main>
    </div>
  );
}
