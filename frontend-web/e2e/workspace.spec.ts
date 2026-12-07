import { test, expect } from "@playwright/test";
import type { Page } from "@playwright/test";
import { spawn } from "node:child_process";
import type { ChildProcess } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { once } from "node:events";
import { join, resolve } from "node:path";

const root = resolve("..");
const base = "http://127.0.0.1:8765";
const localState = join(root, ".data");
const timings: Record<string, number> = {};
let dataDir: string;
let server: ChildProcess | undefined;

async function start() {
  const venvPython = join(root, process.platform === "win32" ? ".venv/Scripts/python.exe" : ".venv/bin/python");
  const python = process.env.KIP_TEST_PYTHON || (existsSync(venvPython) ? venvPython : "python");
  const probe = await fetch(`${base}/ready`).catch(() => undefined);
  if (probe) throw new Error("The browser fixture port is already occupied.");
  server = spawn(python, ["-m", "tests.browser_fixture"], {
    cwd: root, windowsHide: true, stdio: ["pipe", "inherit", "inherit"],
    env: {...process.env, PYTHONPATH: join(root, "backend"), WORKSPACE_AUTH_ENFORCE: "true", DEPLOYMENT_PROFILE: "local", ALLOW_LOCAL_PROVISIONING: "true", LOG_LEVEL: "WARNING",
      WORKSPACE_DB_PATH: join(dataDir, "kip.db"), DOCUMENT_STORAGE_DIR: join(dataDir, "sources"), KIP_BROWSER_CHROMA: join(dataDir, "chroma")},
  });
  await expect.poll(async () => {
    if (server?.exitCode != null) throw new Error(`Fixture API exited with ${server.exitCode}`);
    return (await fetch(`${base}/ready`).catch(() => undefined))?.status;
  }, {timeout: 30000}).toBe(200);
}

async function stop() {
  if (server && server.exitCode === null && server.signalCode === null) {
    const exitSignal = AbortSignal.timeout(8000);
    const exited = once(server, "exit", {signal: exitSignal});
    server.stdin?.end("\n");
    await exited;
  }
  server = undefined;
}

async function navigate(page: Page, label: string) {
  const mobileNav = page.getByRole("navigation", {name: "Mobile navigation"});
  const navigation = await mobileNav.isVisible() ? mobileNav : page.getByRole("navigation", {name: "Main navigation"});
  await navigation.getByRole("button", {name: label, exact: true}).click();
}

test.beforeAll(async () => {
  if (!existsSync(join(root, "frontend-web/dist/index.html"))) throw new Error("Build the production React app before running Playwright.");
  mkdirSync(localState, {recursive: true});
  dataDir = mkdtempSync(join(localState, "browser-"));
  await start();
});

test.afterAll(async () => { await stop(); });

test("workspace persistence, evidence and numerical analytics through the production app", async ({page, context}) => {
  page.on("pageerror", (error) => console.error(`Browser error: ${error.message}`));
  await page.goto("/");
  await expect(page.getByRole("heading", {name: "Welcome to KIP"})).toBeVisible();
  await expect(page.getByRole("button", {name: "Create workspace"})).toBeVisible();
  if (process.env.KIP_SCREENSHOT_DIR) {
    await page.screenshot({path: join(process.env.KIP_SCREENSHOT_DIR, "workspace-onboarding.png"), fullPage: true});
  }
  await page.getByLabel("Workspace name").fill("Release Acceptance Lab");
  await page.getByRole("button", {name: "Create workspace"}).click();
  await expect(page.getByRole("heading", {name: "Workspace overview"})).toBeVisible();
  expect((await context.cookies()).find((cookie) => cookie.name === "kip_browser_session")?.httpOnly).toBe(true);

  await navigate(page, "Document Library");
  const fixtures = ["Atlas", "Beacon", "Cedar", "Delta", "Elm", "Finch"].map((name, index) => ({
    name: `${name.toLowerCase()}-brief.txt`, mimeType: "text/plain",
    buffer: Buffer.from(`${name} places ${index + 2} independently verified sensors in its trial. The audit identifies ${name} as the lead team.`),
  }));
  const ingestionStart = performance.now();
  await page.getByLabel("Choose files").setInputFiles([...fixtures, {name: "quarterly-revenue.csv", mimeType: "text/csv", buffer: Buffer.from("Quarter,Revenue\nQ1,12\nQ2,15\nQ3,18\nQ4,21\n")}]);
  await expect(page.getByRole("row").filter({hasText: "quarterly-revenue.csv"})).toBeVisible();
  timings.ingestSevenFilesMs = Math.round(performance.now() - ingestionStart);
  await page.getByRole("button", {name: "Preview atlas-brief.txt"}).click();
  await expect(page.getByRole("dialog")).toContainText("2 independently verified sensors");
  await page.getByRole("button", {name: "Close", exact: true}).click();

  await navigate(page, "Overview");
  await expect(page.getByRole("heading", {name: "Knowledge activity"})).toBeVisible();
  await expect(page.getByRole("figure", {name: "7 current documents indexed in the last 7 days"})).toBeVisible();
  await page.getByLabel("Activity date range").selectOption("30");
  await expect(page.getByRole("figure", {name: "7 current documents indexed in the last 30 days"})).toBeVisible();
  await page.getByLabel("Activity date range").selectOption("7");

  const analyticsStart = performance.now();
  await navigate(page, "Data Intelligence");
  await expect(page.getByRole("heading", {name: "Dataset preview"})).toBeVisible();
  await page.getByRole("button", {name: "Calculate", exact: true}).click();
  await expect(page.getByRole("heading", {name: "Calculation results"})).toBeVisible();
  await expect(page.getByRole("cell", {name: "Revenue", exact: true}).locator("..")).toContainText("16.5");
  await page.getByLabel("Operation").selectOption("period_comparison");
  await page.getByRole("button", {name: "Calculate", exact: true}).click();
  await expect(page.getByText("Growth (%)")).toBeVisible();
  await expect(page.locator(".metric").filter({hasText: "Growth (%)"})).toContainText("75");
  await expect(page.locator(".metric").filter({hasText: "Highest period"})).toContainText("Q4");
  await expect(page.getByRole("row").filter({hasText: "16.67"})).toContainText("Q4");
  await expect(page.locator(".recharts-surface").first()).toBeVisible();
  const calculation = page.waitForEvent("download");
  await page.getByRole("button", {name: "Export calculation"}).click();
  await expect(await (await calculation).suggestedFilename()).toBe("kip-calculation.json");
  timings.analyticsTwoOperationsMs = Math.round(performance.now() - analyticsStart);
  if (process.env.KIP_SCREENSHOT_DIR) {
    await page.screenshot({path: join(process.env.KIP_SCREENSHOT_DIR, "analytics-growth.png"), fullPage: true});
  }

  await navigate(page, "Knowledge Chat");
  await page.getByText("Document scope", {exact: false}).click();
  await page.getByLabel("atlas-brief.txt", {exact: true}).check();
  await page.getByLabel("Your question").fill("How many independently verified sensors did Atlas use?");
  const retrievalStart = performance.now();
  await page.getByRole("button", {name: "Ask KIP"}).click();
  await expect(page.getByText(/Atlas places 2 independently/)).toBeVisible();
  timings.browserRagMs = Math.round(performance.now() - retrievalStart);
  await page.getByRole("button", {name: "Source 1", exact: true}).first().click();
  await expect(page.getByRole("dialog")).toContainText("atlas-brief.txt");
  await page.getByRole("button", {name: "Close", exact: true}).click();
  if (process.env.KIP_SCREENSHOT_DIR) {
    await page.getByText("Document scope", {exact: false}).click();
    await page.screenshot({path: join(process.env.KIP_SCREENSHOT_DIR, "chat-with-sources.png"), fullPage: true});
  }

  await navigate(page, "Agent Studio");
  await page.getByText("Document scope", {exact: false}).click();
  for (const doc of fixtures) await page.getByLabel(doc.name, {exact: true}).check();
  await page.getByRole("textbox", {name: "Workflow task"}).fill("Summarize each of the six selected documents and include a citation map.");
  await page.getByRole("button", {name: "Run workflow"}).click();
  await expect(page.getByText("6 selected · 6 represented in synthesis · 0 uncovered")).toBeVisible();
  for (const doc of fixtures) await expect(page.getByRole("heading", {name: doc.name, exact: true})).toBeVisible();
  await expect(page.locator("svg[id^='kip-diagram-']")).toBeVisible({timeout: 20000});
  if (process.env.KIP_SCREENSHOT_DIR) {
    await page.screenshot({path: join(process.env.KIP_SCREENSHOT_DIR, "agent-six-documents.png"), fullPage: true});
  }

  for (const workflow of ["Compare documents", "Find contradictions"]) {
    await page.getByRole("button", {name: new RegExp(workflow)}).click();
    await page.getByRole("textbox", {name: "Workflow task"}).fill("Check the sensor count reported in each selected source.");
    await page.getByRole("button", {name: "Run workflow"}).click();
    await expect(page.getByText("6 selected · 6 represented in synthesis · 0 uncovered")).toBeVisible();
  }

  if (process.env.KIP_SCREENSHOT_DIR) {
    const screenshotDir = process.env.KIP_SCREENSHOT_DIR;
    mkdirSync(screenshotDir, {recursive: true});
    for (const [viewport, width, height] of [["desktop", 1440, 1050], ["mobile", 390, 844]] as const) {
      await page.setViewportSize({width, height});
      for (const theme of ["dark", "light"] as const) {
        const themeButton = page.getByRole("button", {name: `Switch to ${theme} theme`});
        if (await themeButton.isVisible()) await themeButton.click();
        for (const [name, slug] of [["Overview", "overview"], ["Knowledge Chat", "chat"], ["Agent Studio", "studio"], ["Data Intelligence", "analytics"], ["Document Library", "library"], ["Settings & System", "settings"]]) {
          await navigate(page, name);
          await expect(page.locator("main h1")).toBeVisible();
          await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width + 2);
          await page.screenshot({path: join(screenshotDir, `${viewport}-${theme}-${slug}.png`), fullPage: true, animations: "disabled"});
        }
      }
    }
    await page.setViewportSize({width: 1440, height: 1050});
    writeFileSync(join(screenshotDir, "performance.json"), JSON.stringify(timings, null, 2));
  }

  await navigate(page, "Settings & System");
  const saved = page.waitForEvent("download");
  await page.getByRole("button", {name: "Export recovery JSON"}).click();
  const downloaded = await saved;
  const recoveryPath = await downloaded.path();
  const recovery = JSON.parse(readFileSync(recoveryPath, "utf8"));
  await page.getByRole("button", {name: "Disconnect", exact: true}).click();
  await expect(page.getByRole("button", {name: "Connect workspace", exact: true})).toBeVisible();
  await page.getByLabel("Import recovery JSON").setInputFiles({name: "recovery.json", mimeType: "application/json", buffer: Buffer.from(JSON.stringify(recovery))});
  await expect(page.getByRole("button", {name: "Release Acceptance Lab"})).toBeVisible();

  await stop();
  await start();
  await page.reload();
  await expect(page.getByRole("heading", {name: "Workspace overview"})).toBeVisible();
  await navigate(page, "Knowledge Chat");
  await page.getByRole("button", {name: "How many independently verified sensors did Atlas use?"}).click();
  await expect(page.getByText(/Atlas places 2 independently/)).toBeVisible();
  await navigate(page, "Document Library");
  await expect(page.getByRole("row").filter({hasText: "atlas-brief.txt"})).toBeVisible();
  await page.getByLabel("Replace atlas-brief.txt").setInputFiles({name: "atlas-brief.txt", mimeType: "text/plain", buffer: Buffer.from("Atlas expanded to eight verified sensors in the second trial.")});
  await expect(page.getByText("indexed", {exact: true})).toBeVisible();
  await page.getByRole("button", {name: "Reindex atlas-brief.txt"}).click();
  await expect(page.getByRole("button", {name: "Reindex atlas-brief.txt"})).toBeEnabled();
  await page.getByRole("button", {name: "Preview atlas-brief.txt"}).click();
  await expect(page.getByRole("dialog")).toContainText("eight verified sensors");
  await page.getByRole("button", {name: "Close", exact: true}).click();
  await page.getByRole("button", {name: "Delete atlas-brief.txt"}).click();
  await page.getByRole("button", {name: "Delete document", exact: true}).click();
  await expect(page.getByRole("row").filter({hasText: "atlas-brief.txt"})).toHaveCount(0);

  await page.getByRole("button", {name: "Release Acceptance Lab"}).click();
  await page.getByLabel("Workspace name").fill("Isolated Lab");
  await page.getByRole("button", {name: "Create workspace"}).click();
  await expect(page.getByRole("button", {name: "Isolated Lab"})).toBeVisible();
  await navigate(page, "Document Library");
  await expect(page.getByText("Your library is empty")).toBeVisible();
  await page.getByLabel("Choose files").setInputFiles({name: "empty.txt", mimeType: "text/plain", buffer: Buffer.alloc(0)});
  await expect(page.getByText(/Uploaded file is empty/)).toBeVisible();
  const largeStart = performance.now();
  const large = Buffer.from(Array.from({length: 1500}, (_, i) => `Entry ${i + 1}. The acceptance archive records a reproducible sensor calibration step.\n`).join(""));
  await page.getByLabel("Choose files").setInputFiles({name: "calibration-archive.txt", mimeType: "text/plain", buffer: large});
  await expect(page.getByRole("row").filter({hasText: "calibration-archive.txt"})).toBeVisible();
  timings.multiChunkUploadMs = Math.round(performance.now() - largeStart);
  timings.multiChunkUploadBytes = large.length;
  if (process.env.KIP_SCREENSHOT_DIR) {
    writeFileSync(join(process.env.KIP_SCREENSHOT_DIR, "performance.json"), JSON.stringify(timings, null, 2));
  }
});
