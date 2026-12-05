import assert from "node:assert/strict";
import test from "node:test";
import { consumeRun } from "../app/lib/stream.ts";

const frame = (seq, type = "node_completed", run_id = "one") =>
  "data: " +
  JSON.stringify({ seq, type, run_id, data: { label: "café" } }) +
  "\r\n\r\n";
const bytes = (input) =>
  new ReadableStream({
    start(controller) {
      for (const byte of new TextEncoder().encode(input))
        controller.enqueue(Uint8Array.of(byte));
      controller.close();
    },
  });
test("handles split UTF-8, split delimiters and replay without duplicate nodes", async () => {
  const events = [];
  await consumeRun(
    bytes(frame(1) + frame(1) + frame(2, "run_completed")),
    (e) => events.push(e),
  );
  assert.deepEqual(
    events.map((e) => e.seq),
    [1, 2],
  );
  assert.equal(events[0].data.label, "café");
});
test("controlled run_failed terminates", async () => {
  const events = [];
  await consumeRun(bytes(frame(1, "run_failed")), (e) => events.push(e.type));
  assert.deepEqual(events, ["run_failed"]);
});
for (const [name, input, reason] of [
  ["early EOF", frame(1), /without an outcome/],
  ["gap", frame(1) + frame(3), /Missing event/],
  [
    "cross-run frames",
    frame(1) + frame(2, "run_completed", "two"),
    /changed run ID/,
  ],
  ["malformed envelope", "data: {}\n\n", /Invalid event/],
])
  test(name, async () => {
    await assert.rejects(
      consumeRun(bytes(input), () => {}),
      reason,
    );
  });
