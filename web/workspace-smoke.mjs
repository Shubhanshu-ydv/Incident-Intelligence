// Run against a local production build with a simulated HTTP boundary and no live account.
import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { chromium } from "playwright-core";
import { preview } from "vite";

const app = await preview({
  preview: { host: "127.0.0.1", port: 0, open: false },
});
const browser = await chromium.launch({ channel: "chrome", headless: true });
const user = {
  id: randomUUID(),
  email: "student@example.invalid",
  role: "User",
};
const site = {
  location: "B3",
  department: "Accounts",
  room: "Accounts Office",
};
const service = {
  name: "Fee reconciliation",
  category: "Finance and Aid",
  sites: [site],
};
const ticket = {
  incident_id: "INC-ABCD1234",
  status: "Open",
  timeline: [],
  symptoms: [],
  reported_at: new Date().toISOString(),
};
const chat = [];
const failures = [];
let attempts = 0;
try {
  const page = await browser.newPage({
    viewport: { width: 1360, height: 860 },
    reducedMotion: "reduce",
  });
  page.setDefaultTimeout(8000);
  page.on("pageerror", (error) => failures.push(error.message));
  const origin = "http://127.0.0.1:" + app.httpServer.address().port;
  await page.route("**/*", async (route) => {
    const req = route.request();
    const { origin: host, pathname: path, searchParams } = new URL(req.url());
    if (host === origin) return route.continue();
    const reply = (json, status = 200) => route.fulfill({ json, status });
    if (path === "/config")
      return reply({
        url: "https://fixture.supabase.co",
        key: "sb_publishable_fixture",
      });
    if (path === "/auth/v1/token")
      return reply({
        user,
        access_token: randomUUID(),
        refresh_token: randomUUID(),
        token_type: "bearer",
        expires_in: 3600,
      });
    if (path === "/me")
      return reply({
        ...user,
        services: [service],
        spaces: [site],
        categories: [service.category],
      });
    if (path === "/metrics") return reply({ total: 26, active: 1, Block: [] });
    if (path === "/incidents" && req.method() === "POST") {
      if (++attempts === 1)
        return reply({ detail: "Service unavailable" }, 503);
      Object.assign(ticket, req.postDataJSON());
      return reply(ticket);
    }
    if (path === "/incidents")
      return reply({
        items: ticket.title ? [ticket] : [],
        total: 26,
        page_size: 25,
        page: Number(searchParams.get("page")),
      });
    if (path === "/incidents/" + ticket.incident_id) return reply(ticket);
    if (path === "/sessions")
      return reply(
        chat.length
          ? [
              {
                id: "session",
                title: "Fee question",
                active: ticket.incident_id,
                created_at: ticket.reported_at,
              },
            ]
          : [],
      );
    if (path === "/sessions/session") return reply(chat);
    if (path === "/chat") {
      const { active, question, session_id } = req.postDataJSON();
      if (
        chat.length ? session_id !== "session" : active !== ticket.incident_id
      )
        return reply({ detail: "Lost context" }, 422);
      chat.push({
        id: randomUUID(),
        question,
        session_id: "session",
        route: "HYBRID",
        sources: ["HIST-4001"],
        presentation: {
          synthetic_guidance: true,
          matches: ["HIST-4001"],
          reply: { parts: ["fixes"] },
        },
        answer:
          "Synthetic examples · Fee reconciliation · The cause of this report is unconfirmed.\n\n" +
          (chat.length
            ? "Resolution time\nAverage resolution time across 5 similar verified cases · 60.20 minutes."
            : "Previously worked\nCheck the term mapping.\n\n" +
              "Confirm the original request, account, term and receipt with the designated office.\n\n".repeat(
                6,
              )),
      });
      return reply(chat.at(-1));
    }
    return route.abort();
  });
  await page.goto(origin);
  await page.getByLabel("Email", { exact: true }).fill(user.email);
  await page.getByLabel("Password", { exact: true }).fill(randomUUID());
  const button = (name) =>
    page.getByRole("button", { name, exact: true }).first();
  await button("Sign in").click();
  await page.locator(".metrics").waitFor();
  await button("Incidents").click();
  await button("Last page").click();
  await page.getByText("Page 2 of 2", { exact: true }).first().waitFor();
  await page.getByLabel("Filter block").selectOption("B3");
  await page.getByText("Page 1 of 2", { exact: true }).first().waitFor();
  await button("Clear filters").click();
  await button("Report incident").click();
  for (const [name, value] of Object.entries(site))
    await page
      .locator('select[name="' + name + '"]')
      .selectOption({ label: value });
  await page
    .getByLabel("Campus service", { exact: true })
    .selectOption({ label: service.name });
  await page.locator('input[name="title"]').fill("Debit without receipt");
  await page
    .locator('textarea[name="description"]')
    .fill("Payment went through but credit missing");
  await button("Create incident").click();
  await page
    .getByRole("alert")
    .filter({ hasText: "Service unavailable" })
    .waitFor();
  assert.equal(
    await page.locator('input[name="title"]').inputValue(),
    "Debit without receipt",
  );
  await button("Create incident").click();
  await page.locator(".ticket-grid").waitFor();
  await page.reload();
  await button("Investigate").click();
  await button("Ask").click();
  await page.locator(".message").first().waitFor();
  assert.equal(
    await page.locator('.message [role="note"]').count(),
    1,
    "Guidance needs an accessible source label",
  );
  await button("Average time?").click();
  await page.locator(".message").nth(1).waitFor();
  assert.equal(chat.length, 2);
  await page.setViewportSize({ width: 390, height: 844 });
  const visibleAnswer = () =>
    page.evaluate(() => {
      const feed = document.querySelector(".chat-flow");
      const answer = feed.querySelector(".message:last-child [role=note]");
      const rect = answer.getBoundingClientRect();
      const area = feed.getBoundingClientRect();
      return (
        rect.top >= area.top &&
        rect.bottom <= area.bottom &&
        document.documentElement.scrollWidth <= innerWidth
      );
    });
  await page.waitForFunction(
    () => {
      const feed = document.querySelector(".chat-flow");
      const latest = [...feed.querySelectorAll(".message:last-child p")].find(
        (el) => el.textContent.includes("Average resolution time"),
      );
      if (!latest) return false;
      return (
        latest.getBoundingClientRect().bottom <=
        feed.getBoundingClientRect().bottom
      );
    },
    null,
    { timeout: 3000 },
  );
  assert.ok(
    await visibleAnswer(),
    "Keep the latest guidance visible on a phone",
  );
  assert.deepEqual(failures, []);
  console.log(
    "PASS: paging, failed save + retry, refresh, ticket context, labelled evidence and follow-up",
  );
} finally {
  await browser.close();
  await app.close();
}
