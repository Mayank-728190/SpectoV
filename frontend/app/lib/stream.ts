/** Parse the sequenced NeuroRoute SSE contract. Never display a partial stream as success. */
export type RunEvent = {
  run_id: string;
  seq: number;
  type: string;
  data: Record<string, unknown>;
};
const terminal = new Set(["run_completed", "run_failed"]);

export async function consumeRun(
  body: ReadableStream<Uint8Array>,
  onEvent: (event: RunEvent) => void,
): Promise<void> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = "",
    runId: string | undefined,
    last = 0,
    finished = false;
  try {
    while (!finished) {
      const { done, value } = await reader.read();
      buffer += decoder.decode(value, { stream: !done });
      const blocks = buffer.replaceAll("\r\n", "\n").split("\n\n");
      buffer = blocks.pop() ?? "";
      for (const block of blocks) {
        const data = block
          .split("\n")
          .filter((line) => line.startsWith("data:"))
          .map((line) => line.slice(5).trimStart())
          .join("\n");
        if (!data) continue;
        const event = JSON.parse(data) as RunEvent;
        if (
          !event ||
          typeof event.run_id !== "string" ||
          !event.run_id ||
          !Number.isInteger(event.seq) ||
          event.seq < 1 ||
          typeof event.type !== "string" ||
          !event.data ||
          typeof event.data !== "object"
        )
          throw new Error("Invalid event envelope. Inspect the recorded run.");
        runId ??= event.run_id;
        if (event.run_id !== runId) throw new Error("Stream changed run ID.");
        if (event.seq <= last) continue; // tolerate replay, not gaps
        if (event.seq !== last + 1)
          throw new Error("Missing event. Inspect run history.");
        last = event.seq;
        onEvent(event);
        if (terminal.has(event.type)) {
          finished = true;
          break;
        }
      }
      if (done && !finished)
        throw new Error(
          "Stream ended without an outcome. Inspect run history.",
        );
    }
  } finally {
    try {
      await reader.cancel();
    } finally {
      reader.releaseLock();
    }
  }
}

export async function apiError(response: Response): Promise<Error> {
  if (response.status === 401)
    return new Error(
      "Authentication required. Set the bearer token in Configuration.",
    );
  const payload = await response.json().catch(() => ({}));
  const detail =
    typeof payload.detail === "string"
      ? payload.detail
      : Array.isArray(payload.detail)
        ? payload.detail
            .map((d: { msg?: string }) => d.msg || "Invalid input")
            .join("; ")
        : response.statusText;
  return new Error(`HTTP ${response.status}: ${detail || "Request failed"}`);
}
