import { chromium } from "playwright-core";
import { preview } from "vite";
import { readFileSync } from "node:fs";
import assert from "node:assert/strict";
const { users, title, desc, port } = JSON.parse(readFileSync(0, "utf8"));
if (!Number.isSafeInteger(port) || port < 1 || port > 65535)
  throw Error("Invalid API port");
const app = await preview({
  preview: { host: "127.0.0.1", port: 58452, strictPort: true, open: false },
});
const browser = await chromium.launch({ channel: "chrome", headless: true });
const errors = [];
const button = (p, name) =>
  p.getByRole("button", { name, exact: true }).first();
const click = (p, name) => button(p, name).click();
const on = (p, path, method = "GET") =>
  p
    .waitForResponse(
      (r) =>
        new URL(r.url()).pathname === path && r.request().method() === method,
      { timeout: 45000 },
    )
    .then(async (r) => {
      assert.equal(r.status(), 200);
      return await r.json();
    });
const width = async (p) =>
  assert.ok(
    await p.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth + 1,
    ),
  );
let stage = "login";
async function login(role) {
  const page = await browser.newPage({
    viewport: { width: 1472, height: 936 },
    reducedMotion: "reduce",
  });
  page.setDefaultTimeout(25000);
  page.on("pageerror", (e) => errors.push(e.name));
  page.on("response", (r) => {
    if (r.status() >= 400)
      console.log("http", r.status(), new URL(r.url()).pathname.split("/")[1]);
  });
  await page.addInitScript(() => localStorage.setItem("atlas-theme", "dark"));
  // Only the authentication boundary is simulated. No requests leave loopback.
  await page.route("**/*", (route) => {
    const { origin, pathname, search } = new URL(route.request().url());
    if (origin === "http://127.0.0.1:58452") return route.continue();
    if (origin === "http://127.0.0.1:8001")
      return route.continue({
        url: "http://127.0.0.1:" + port + pathname + search,
      });
    if (origin !== "https://fixture.supabase.co") return route.abort();
    const { id, email, session } = users[role];
    if (
      pathname === "/auth/v1/token" &&
      route.request().postDataJSON().email === email
    )
      return route.fulfill({
        json: {
          user: { id, email },
          access_token: session,
          refresh_token: crypto.randomUUID(),
          token_type: "bearer",
          expires_in: 3600,
        },
      });
    if (pathname === "/auth/v1/logout") return route.fulfill({ status: 204 });
    return route.abort();
  });
  await page.goto("http://127.0.0.1:58452");
  await page.getByLabel("Email", { exact: true }).fill(users[role].email);
  await page.getByLabel("Password", { exact: true }).fill(crypto.randomUUID());
  const stats = on(page, "/metrics");
  await click(page, "Sign in");
  const data = await stats;
  await page.locator(".metrics").waitFor();
  console.log(role, "signed in", data.total, data.active, data.resolved);
  return [page, data];
}
async function signOut(page, role) {
  stage = role + " sign out";
  await page.bringToFront();
  await click(page, "Sign out");
  await page.getByLabel("Email", { exact: true }).waitFor();
  console.log(role, "signed out");
  await page.close();
}
async function openTicket(p, id) {
  await click(p, "Incidents");
  const input = p.getByLabel("Search incidents", { exact: true });
  await input.fill(id);
  await input.press("Enter");
  await p
    .locator("tbody tr")
    .filter({ hasText: id })
    .first()
    .locator("button.link")
    .click();
  await p.locator(".ticket-grid").waitFor();
}
try {
  const [student, first] = await login("User");
  await student.setViewportSize({ width: 390, height: 844 });
  await width(student);
  await student.setViewportSize({ width: 1472, height: 936 });
  stage = "create";
  await click(student, "Report incident");
  for (let [name, value] of Object.entries({
    location: "B3",
    department: "Accounts",
    room: "Accounts Office",
  }))
    await student
      .locator("select[name=" + name + "]")
      .selectOption({ label: value });
  await student
    .getByLabel("Campus service", { exact: true })
    .selectOption({ label: "Fee reconciliation" });
  await student.locator("input[name=title]").fill(title);
  await student.locator("textarea[name=description]").fill(desc);
  const ticket = on(student, "/incidents", "POST");
  await click(student, "Create incident");
  const id = (await ticket).incident_id;
  await student.locator(".ticket-grid").waitFor();
  stage = "AI guidance";
  const ans = on(student, "/chat", "POST");
  await click(student, "Investigate");
  await click(student, "Ask");
  const a = await ans;
  console.log(a.route, a.sources.length, !!a.presentation.synthetic_guidance);
  assert.equal(a.route, "HYBRID");
  assert.ok(a.sources.some((key) => key.startsWith("HIST-")));
  assert.ok(a.presentation.synthetic_guidance);
  await student.locator(".message [role=note]").first().waitFor();
  const follow = on(student, "/chat", "POST");
  await click(student, "Average time?");
  const f = await follow;
  assert.equal(a.session_id, f.session_id);
  assert.ok(/minutes/i.test(f.answer));
  await student.locator(".message").nth(1).waitFor();
  await student.waitForTimeout(750);
  if (process.env.ATLAS_CAPTURE === "1") {
    await student.evaluate(() => window.scrollTo(0, 0));
    await student.screenshot({ path: "test-results/guidance.png" });
  }
  await student.setViewportSize({ width: 390, height: 844 });
  await student.waitForTimeout(700);
  await width(student);
  if (process.env.ATLAS_CAPTURE === "1") {
    await student.setViewportSize({ width: 430, height: 960 });
    await student.evaluate(() => window.scrollTo(0, 0));
    await student.waitForTimeout(500);
    await student.screenshot({ path: "test-results/guidance-mobile.png" });
  }
  await student.setViewportSize({ width: 1472, height: 936 });
  await signOut(student, "User");
  stage = "assign";
  const [admin, after] = await login("Admin");
  assert.equal(after.total, first.total + 1);
  assert.equal(after.active, first.active + 1);
  await openTicket(admin, id);
  const assign = on(admin, "/incidents/" + id, "PATCH");
  await admin
    .getByLabel("Assign", { exact: true })
    .selectOption(users.Analyst.id);
  await assign;
  const [analyst] = await login("Analyst");
  await openTicket(analyst, id);
  stage = "resolve";
  for (const value of ["Investigating", "Resolved"]) {
    const ag = on(analyst, "/incidents/" + id, "PATCH");
    await analyst.getByLabel("Status", { exact: true }).selectOption(value);
    await ag;
    await analyst
      .locator(".detail-labels .status-dot")
      .filter({ hasText: value })
      .waitFor();
  }
  for (const [name, value] of Object.entries({
    root_cause: "Stale term mapping in the sample ledger",
    diagnostic_steps: "Compared term codes on a sample receipt",
    resolution_steps: "Corrected term in the test ledger",
    prevention_steps: "Check term before import",
    outcome: "One sample credit appears in the correct term",
  }))
    await analyst
      .locator("[name=" + name + "]")
      .last()
      .fill(value);
  await analyst.locator("form input[type=checkbox]").last().check();
  await click(analyst, "Submit for review");
  await analyst.getByText("Awaiting review", { exact: true }).waitFor();
  await signOut(analyst, "Analyst");
  stage = "verify";
  await admin.reload();
  await click(admin, "Verify resolution");
  await admin.getByText("Verified resolution", { exact: true }).waitFor();
  stage = "analytics";
  for (const screen of ["Overview", "Analytics"]) {
    const metric = on(admin, "/metrics");
    await click(admin, screen);
    const result = await metric;
    assert.equal(result.resolved, first.resolved + 1);
    assert.equal(result.active, first.active);
    console.log(screen, result.total, result.active, result.resolved);
    await admin.locator(".metrics").waitFor();
    await width(admin);
  }
  await signOut(admin, "Admin");
  assert.deepEqual(errors, []);
  console.log("PASS journey");
} catch (e) {
  console.log(
    "failed",
    stage,
    e.name,
    e.message.split("\n").slice(0, 8).join("\n"),
    e.stack.split("\n").find((x) => x.includes("journey.mjs:")),
  );
  process.exitCode = 1;
} finally {
  await browser.close();
  await app.close();
}
