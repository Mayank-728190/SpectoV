import { test, expect } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { readFile } from "node:fs/promises";
import path from "node:path";

test("historical run: toggle both executed graphs, inspect quote and read measured comparisons", async ({
  page,
}) => {
  const root = path.resolve("..");
  const python =
    process.env.REPLAY_PYTHON ||
    path.join(
      root,
      ".venv",
      process.platform === "win32" ? "Scripts/python.exe" : "bin/python",
    );
  const fixture = JSON.parse(
    execFileSync(python, [path.join(root, "scripts/ui_replay_fixture.py")], {
      encoding: "utf8",
    }),
  );
  expect(fixture.run.result.plans).toHaveLength(2);
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const origin = "http://neuroroute.invalid";
  const staticDir = path.resolve(".next/static");
  // Offline replay only: serve the built assets, measured reports and in-process API
  // record inside Playwright. Never launch Next, Uvicorn, Docker or an HTTP listener.
  await page.route("**/*", async (route) => {
    const { origin: host, pathname } = new URL(route.request().url());
    if (host !== origin) return route.abort();
    if (pathname === "/")
      return route.fulfill({
        path: path.resolve(".next/server/app/index.html"),
        contentType: "text/html",
      });
    if (pathname.startsWith("/_next/static/")) {
      const file = path.resolve(
        staticDir,
        pathname.slice("/_next/static/".length),
      );
      if (!file.startsWith(staticDir + path.sep)) return route.abort();
      return route.fulfill({ path: file });
    }
    if (pathname === "/api/v1/analytics/summary")
      return route.fulfill({ json: fixture.analytics });
    if (pathname === "/api/v1/runs/" + fixture.run.run_id)
      return route.fulfill({ json: fixture.run });
    for (const name of [
      "grounding-before",
      "grounding-after",
      "local-smoke-verified",
    ]) {
      if (pathname === "/api/v1/benchmarks/" + name)
        return route.fulfill({
          path: path.join(root, "benchmarks/reports", name + ".json"),
          contentType: "application/json",
        });
    }
    return route.fulfill({ status: 404, body: "Not in offline replay" });
  });
  await page.goto(origin);
  await page.getByRole("button", { name: "Analytics" }).click();
  await page.getByRole("button", { name: "Inspect", exact: true }).click();
  await expect(
    page.getByText(fixture.run.result.answer, { exact: true }).first(),
  ).toBeVisible();
  const attempt = page.getByLabel("Inspect execution attempt");
  await expect(page.locator(".react-flow__node")).toHaveCount(
    fixture.run.result.plans[1].nodes.length,
  );
  await attempt.selectOption(fixture.run.result.plans[0].id);
  await expect(page.locator(".react-flow__node")).toHaveCount(
    fixture.run.result.plans[0].nodes.length,
  );
  await page.getByText(/^Source chunk/).click();
  await expect(page.getByText(/source-1.txt · characters/)).toBeVisible();
  await page.getByRole("button", { name: "Baseline Comparison" }).click();
  const after = JSON.parse(
    await readFile(
      path.join(root, "benchmarks/reports/grounding-after.json"),
      "utf8",
    ),
  );
  await expect(
    page.getByRole("cell", {
      name: after.summary.correct + " / " + after.summary.examples,
      exact: true,
    }),
  ).toBeVisible();
  expect(errors).toEqual([]);
});
