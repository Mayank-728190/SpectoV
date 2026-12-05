import { test, expect } from "@playwright/test";
test("arithmetic streams actual graph and persisted node trace", async ({
  page,
  request,
}) => {
  await page.goto("/");
  await page.getByLabel("Task or arithmetic expression").fill("(12 + 8) * 3");
  await page.getByRole("button", { name: "Run inference" }).click();
  await expect(page.getByText("60", { exact: true })).toBeVisible();
  await expect(page.locator(".react-flow__node")).toHaveCount(3);
  const text = await page.locator("main").innerText();
  const run = text.match(/ID ([0-9a-f-]{36})/);
  expect(run).not.toBeNull();
  const stored = await (await request.get("/api/v1/runs/" + run![1])).json();
  expect(stored.result.answer).toBe("60");
  expect(
    stored.result.traces.map((t: { component: string }) => t.component),
  ).toEqual(["calculator", "answer", "evidence"]);
  for (const trace of stored.result.traces)
    await expect(
      page.locator(".react-flow__node").filter({ hasText: trace.component }),
    ).toHaveCount(1);
  await page.getByRole("button", { name: "Live Node Trace" }).click();
  await expect(page.getByText("run_completed", { exact: true })).toBeVisible();
});
test("uploaded document triggers scoped retrieval and source display", async ({
  page,
}) => {
  await page.goto("/");
  await page.getByLabel("Attach UTF-8 text / PDF").setInputFiles({
    name: "launch.txt",
    mimeType: "text/plain",
    buffer: Buffer.from("NeuroRoute launch city is Pune."),
  });
  await expect(page.getByText("launch.txt", { exact: true })).toBeVisible();
  await page
    .getByLabel("Task or arithmetic expression")
    .fill("NeuroRoute launch city");
  await page.getByRole("button", { name: "Run inference" }).click();
  await expect(
    page.getByText("NeuroRoute launch city is Pune.", { exact: true }).first(),
  ).toBeVisible();
  await expect(
    page.locator(".react-flow__node").filter({ hasText: "retrieve" }),
  ).toHaveCount(1);
  await expect(page.getByText(/^Source chunk/)).toBeVisible();
});
