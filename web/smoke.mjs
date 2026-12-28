import { chromium } from "playwright-core";
const port = Number(process.env.ATLAS_TEST_PORT || 5173);
if (!Number.isInteger(port) || port < 1 || port > 65535) throw Error("Invalid test port");
import { randomUUID } from "node:crypto";
const url = process.env.SUPABASE_URL.replace(/\/$/, "");
if (!/^https:\/\/[a-z0-9]+\.supabase\.co$/.test(url)) process.exit(1);
const email = randomUUID() + "@example.com",
  password = randomUUID() + "Ab1!";
const headers = {
  apikey: process.env.SUPABASE_SECRET_KEY,
  "Content-Type": "application/json",
};
let id,
  browser,
  stage = "create";
try {
  const res = await fetch(url + "/auth/v1/admin/users", {
    headers,
    method: "POST",
    body: JSON.stringify({ email, password, email_confirm: true }),
  });
  if (!res.ok) throw Error();
  const user = await res.json();
  if (user.email !== email || !user.id) throw Error();
  id = user.id;
  stage = "browser";
  browser = await chromium.launch({ channel: "chrome", headless: true });
  const page = await browser.newPage();
  page.setDefaultTimeout(90000);
  page.on("response", (r) => {
    if (r.status() >= 400)
      console.log("HTTP", r.status(), new URL(r.url()).pathname.split("/")[1]);
  });
  await page.goto("http://localhost:" + port);
  stage = "password recovery screen";
  await page.getByRole("button",{name:"Forgot password?"}).click();
  await page.getByRole("button",{name:"Send reset link"}).waitFor();
  await page.getByRole("button",{name:"Back to sign in"}).click();
  stage = "login";
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  await page.getByText("Sign in", { exact: true }).click();
  stage = "metrics";
  await page.locator(".metrics strong").first().waitFor();
  if (
    /unofficial demo|synthetic demo/i.test(
      await page.locator("body").innerText(),
    ) ||
    (await page.locator('.topline [aria-label="Refresh"]').count())
  )
    throw Error("Unexpected dashboard badge or refresh control");
  console.log(
    "total",
    await page.locator(".metrics strong").first().innerText(),
  );
  if (process.argv.includes("--semantic")) {
    stage="assistant planning";
    await page.getByRole("button",{name:"Assistant",exact:true}).first().click();
    for(const [q,match] of [
      ["Currently top 10 most severe incidents?",/Showing 10 active incidents/],
      ["Which of these are in B3?",/LIVE-008/],
      ["tell me the main cause of the live 008?",/stale term mapping/i],
    ]){
      stage=q;
      const index=await page.locator(".message").count();
      await page.locator(".compose input").fill(q);
      await page.locator(".compose button").click();
      const answer=page.locator(".message").nth(index);
      await answer.locator(".planning-status").waitFor({timeout:65000});
      const label=await answer.locator(".planning-status").innerText();
      const response=await answer.innerText();
      console.log(label,response.slice(q.length,q.length+145));
      if (!/Planning [0-9]+ ms/.test(await answer.locator(".evidence-log").first().textContent())) throw Error("Missing turn timing");
      if (q.includes("live 008")) {
        const summary = await answer.locator(".evidence-summary").innerText({timeout:5000});
        if (!/3 of 3 distinct events/.test(summary)) throw Error("Unexpected evidence summary");
      }
      if (!match.test(response) || !/AI online|Backup AI active/i.test(label)) throw Error("Provider plan check");
    }
    console.log("PASS provider-only planner with SQL, follow-up and cause");
  } else if (process.argv.includes("--history")) {
    stage = "linked history";
    await page.keyboard.press("Control+k");
    const dialog=page.getByRole("dialog");
    await dialog.getByRole("textbox").fill("HIST-3407");
    await dialog.locator(".mono").filter({hasText:"HIST-3407"}).first().click();
    await page.getByText(/Initial diagnosis revised/).first().waitFor();
    await page.getByRole("button",{name:/HIST-3742/}).click();
    await page.getByRole("button",{name:/HIST-3407/}).waitFor();
    console.log("PASS linked outage and diagnostic history");
    stage="historical outcomes";
    await page.getByRole("button",{name:"Incidents",exact:true}).first().click();
    for(const [label,count] of [["Vendor pending",32],["Workaround only",42],["Closed without verified fix",150]]){
      await page.getByRole("button",{name:label,exact:true}).first().click();
      await page.locator(".inventory-pager").first().getByText("Showing 1–25 of "+count+" incidents",{exact:true}).waitFor({timeout:15000});
    }
    console.log("PASS three outcome views");
  } else if (process.argv.includes("--casebook")) {
    stage = "casebook";
    await page.getByRole("button", {name:"Assistant",exact:true}).first().click();
    await page.setViewportSize({width:390,height:844});
    await page.locator(".compose input").fill("My exam ticket is blank. Why?");
    await page.locator(".compose button").click();
    await page.getByRole("button",{name:"Preview correct but saved file blank on two devices",exact:true}).click();
    const answer=page.locator(".message").nth(1);
    await answer.getByText(/incompatible template/).first().waitFor();
    const source=answer.locator(".iq-review summary");
    await source.click();
    await answer.locator(".iq-review section").waitFor();
    const first=await source.innerText();
    if (!first.includes("CU3-")) throw Error("Missing case reference");
    await answer.getByRole("button",{name:"What should I check?",exact:true}).click();
    const next=page.locator(".message").nth(2);
    await next.getByText(/Render a dummy ticket/).first().waitFor();
    if ((await next.locator(".iq-review summary").innerText())!==first) throw Error("Lost reference");
    if (await page.evaluate(()=>document.body.scrollWidth>innerWidth)) throw Error("mobile overflow");
    console.log("PASS clarification, case evidence, follow-up and mobile layout");
    stage = "case browser";
    await page.setViewportSize({width:1280,height:900});
    await page.getByRole("button",{name:"Procedures",exact:true}).first().click();
    await page.getByText(/Diagnostic cases · 106/).click();
    await page.getByLabel("Diagnostic service").selectOption("Admit cards");
    await page.getByText("Showing 8 of 20 cases",{exact:true}).waitFor();
    await page.getByRole("button",{name:"Show more cases"}).click();
    await page.getByText("Showing 16 of 20 cases",{exact:true}).waitFor();
    await page.getByLabel("Find a diagnostic case").fill("CU3-006");
    await page.getByText("Showing 1 of 1 cases",{exact:true}).waitFor();
    console.log("PASS case browser, filtering, pagination and ID search");
  } else if (process.argv.includes("--dialogue-only")) {
    stage = "assistant";
    await page
      .getByRole("button", { name: "Assistant", exact: true })
      .first()
      .click();
    const sendQuestion = async (question) => {
      stage = question;
      const count = await page.locator(".message").count();
      await page.locator(".compose input").fill(question);
      await page.locator(".compose button").click();
      const reply = page.locator(".message").nth(count);
      await reply.waitFor();
      return reply;
    };
    const lookup = await sendQuestion("What is the location of LIVE-007?");
    if (!(await lookup.innerText()).includes("204")) throw Error("location");
    const matches = await sendQuestion(
      "Tell me all resolved incidents like LIVE-007",
    );
    await matches.locator("summary").click();
    await matches.locator(".evidence-log li").first().waitFor();
    const pager = matches.locator(".result-pager");
    await pager.getByText("Next", { exact: true }).click();
    if (!(await pager.innerText()).includes("Page 2")) throw Error("paging");
    await page.setViewportSize({ width: 390, height: 844 });
    await page.getByText("New chat", { exact: true }).click();
    await page.locator(".suggestions").waitFor();
    const clarify = await sendQuestion(
      "How should we resolve a network failure in Block E1?",
    );
    await clarify
      .getByRole("button", { name: "Lab network", exact: true })
      .click();
    const service = page.locator(".message").nth(1);
    await service.waitFor();
    if (!(await service.innerText()).includes("SOP-CU02"))
      throw Error("wrong procedure");
    await service.getByText("Average time?", { exact: true }).click();
    const timing = page.locator(".message").nth(2);
    await timing.waitFor();
    if (!(await timing.innerText()).includes("97 verified cases"))
      throw Error("scope changed");
    const cause = await sendQuestion("tell me the main cause of the live 008?");
    stage="cause text";
    const causeText = await cause.locator("p").innerText();
    if (!causeText.includes("3 of 3") || !causeText.includes("stale term mapping") ||
        causeText.split(/\s+/).length > 45 || /Failed attempts|Prevention|Previously worked|minutes/.test(causeText))
      throw Error("Cause answer scope");
    await cause.getByText("View sources (3)", { exact: true }).click();
    stage = "verified fee source";
    await cause.getByRole("button", { name: "HIST-4980" }).waitFor({timeout:8000});
    await cause.getByRole("button", { name: "Explain in simple words" }).click();
    stage="plain cause";
    const simple = page.locator(".message").nth(4);
    await simple.waitFor();
    if (!(await simple.locator("p").innerText()).includes("wrong semester"))
      throw Error("Plain explanation");
    await simple.getByRole("button", { name: "Full investigation" }).click();
    stage="full reply";
    const investigation = page.locator(".message").nth(5);
    await investigation.waitFor();
    stage = "full investigation and case notes";
    const fullText = await investigation.locator("p.brief").innerText();
    await investigation.getByText(/Related case notes/).click();
    await investigation.locator(".iq-notes").getByText(/KB-CU001/).waitFor();
    if (!["Possible cause","Failed attempts","61.67 minutes","Procedure and escalation","Prevention"].every(x=>fullText.includes(x)))
      throw Error("Full investigation");
    console.log("PASS scoped answer, citations, plain follow-up, full report",await investigation.locator("small").first().innerText());
    if (await page.evaluate(() => document.body.scrollWidth > innerWidth))
      throw Error("overflow");
    console.log(
      "PASS signed-in assistant location, references, execution details, paging, mobile clarification and timing",
    );
    stage = "published knowledge";
    await page.setViewportSize({width:1280,height:900});
    await page.getByRole("button", {name:"Procedures",exact:true}).first().click();
    await page.locator("summary").filter({hasText:"Case library"}).click();
    await page.getByLabel("Case outcome").selectOption("partial");
    await page.locator(".iq-notes section").first().waitFor();
    const labels=await page.locator(".iq-notes strong").allInnerTexts();
    if (!labels.length || labels.some(x=>x!=="PARTIAL")) throw Error("Case outcome filter");
    console.log("PASS published case library and outcome filter");
  } else {
    const [total, active] = (
      await page.locator(".metrics strong").allInnerTexts()
    ).map((v) => Number(v.replaceAll(",", "")));
    const pages = Math.ceil(total / 25),
      lastSize = ((total - 1) % 25) + 1;
    const fmt = (n) => n.toLocaleString("en-US");
    stage = "priority";
    await page
      .locator(".dash-stats article")
      .nth(2)
      .getByRole("button")
      .click();
    await page.locator(".incident-table tbody tr").first().waitFor();
    if (
      (await page.getByLabel("Severity", { exact: true }).inputValue()) !==
        "Critical" ||
      (await page.locator("tbody tr").count()) !==
        (await page.locator("tbody .Critical").count())
    )
      throw Error("wrong priority");
    await page.keyboard.press("Control+k");
    const dialog = page.getByRole("dialog");
    await dialog.getByRole("textbox").fill("LIVE-005");
    await dialog
      .locator(".mono")
      .filter({ hasText: "LIVE-005" })
      .first()
      .waitFor({ timeout: 10000 });
    await dialog
      .locator("button")
      .filter({ has: page.locator(".mono") })
      .first()
      .click();
    await page.getByText("Timeline", { exact: true }).waitFor();
    await page
      .getByRole("button", { name: "Back to Incidents", exact: true })
      .click();
    await page.locator(".incident-table tbody tr").first().waitFor();
    if (
      (await page.getByLabel("Severity", { exact: true }).inputValue()) !==
      "Critical"
    )
      throw Error("lost severity");
    console.log("PASS critical queue, workspace search, detail and back");
    stage = "campus";
    await page.getByRole("button", { name: "Report incident" }).click();
    await page.locator('select[name="location"]').selectOption("B1");
    await page
      .locator('select[name="department"]')
      .selectOption("Scholarships");
    await page.locator('select[name="room"]').selectOption("204");
    stage = "campus service";
    await page
      .getByLabel("Campus service", { exact: true })
      .selectOption("Scholarship portal");
    await page.getByText("View CU location source", { exact: false }).waitFor();
    await page.getByRole("button", { name: "Incidents", exact: true }).click();
    stage = "pagination";
    const topPager = page.locator(".inventory-pager").first();
    const bottomPager = page.locator(".inventory-pager").last();
    const expectPager = async (target, text) =>
      target.getByText(text, { exact: true }).waitFor({ timeout: 25000 });
    await expectPager(topPager, `Page 1 of ${pages}`);
    await topPager.getByRole("button", { name: "Last page" }).click();
    await expectPager(bottomPager, `Page ${pages} of ${pages}`);
    await expectPager(
      topPager,
      `Showing ${fmt(total - lastSize + 1)}–${fmt(total)} of ${fmt(total)} incidents`,
    );
    if (
      (await page.locator("tbody tr").count()) !== lastSize ||
      !(await bottomPager.getByText("Next", { exact: true }).isDisabled())
    )
      throw Error("last page");
    await bottomPager.getByText("Previous", { exact: true }).click();
    await expectPager(topPager, `Page ${pages - 1} of ${pages}`);
    await topPager.getByRole("button", { name: "First page" }).click();
    await expectPager(topPager, `Page 1 of ${pages}`);
    await page.getByRole("button", { name: "Active", exact: true }).click();
    await expectPager(topPager, `Page 1 of ${Math.ceil(active / 25)}`);
    await page.setViewportSize({ width: 375, height: 844 });
    await topPager.getByText("Next", { exact: true }).click();
    await expectPager(
      bottomPager,
      `Showing 26–${fmt(Math.min(50, active))} of ${fmt(active)} incidents`,
    );
    await page.locator("tbody tr").first().locator(".link").click();
    await page.getByText("Timeline", { exact: true }).waitFor();
    await page.goBack();
    await expectPager(topPager, "Page 2 of " + Math.ceil(active / 25));
    if (await topPager.evaluate((el) => el.scrollWidth > el.clientWidth))
      throw Error("pagination overflow");
    await page
      .getByRole("button", { name: "All incidents", exact: true })
      .click();
    await expectPager(topPager, `Page 1 of ${pages}`);
    await page.setViewportSize({ width: 1280, height: 720 });
    console.log("PASS inventory pages, filters, first and last, mobile");
    if (!process.argv.includes("--pagination-only")) {
      stage = "block";
      await page.getByLabel("Filter block").selectOption("A2");
      await page.getByLabel("Filter department").selectOption("Student Care");
      stage = "inventory";
      await page.getByPlaceholder("ID, service, room…").fill("LIVE-001");
      await page.getByRole("button", { name: "Search", exact: true }).click();
      stage = "row";
      await page
        .locator("tbody tr")
        .filter({ hasText: "LIVE-001" })
        .locator(".link")
        .click();
      stage = "details";
      await page.getByText("Timeline", { exact: true }).waitFor();
      await page.setViewportSize({ width: 390, height: 844 });
      await page.getByText("Investigate", { exact: true }).click();
      stage = "chat";
      await page.getByText("Ask", { exact: true }).click();
      await page.locator(".message").first().waitFor();
      console.log(
        "route",
        await page.locator(".message small").first().innerText(),
      );
      await page
        .locator(".compose input")
        .fill("What approach failed last time?");
      await page.getByText("Ask", { exact: true }).click();
      await page.locator(".message").nth(1).waitFor();
      console.log(
        "PASS sign-in, metrics, ticket, mobile investigation, follow-up",
      );
      const means = [];
      for (const [code, service] of [
        ["LIVE-005", "Library circulation"],
        ["LIVE-001", "CUIMS sign-in"],
      ]) {
        stage = "combined " + code;
        await page
          .locator(".compose input")
          .fill(
            "How can we resolve LIVE-001 based on similar historical incidents? What were the possible root causes, successful solutions, failed attempts, and average resolution time?".replace(
              "LIVE-001",
              code,
            ),
          );
        await page.getByText("Ask", { exact: true }).click();
        const bubble = page.locator(".message").nth(2 + means.length);
        await bubble.waitFor({ timeout: 65000 });
        const reply = await bubble.locator("p").innerText();
        const route = await bubble.locator("small").innerText();
        const durations = [...reply.matchAll(/HIST-\d+ \((\d+) min\)/g)].map(
          (x) => Number(x[1]),
        );
        if (route.includes("AI analysis") && !reply.includes("AI assessment"))
          throw Error("Missing model output");
        const mean = (
          durations.reduce((sum, n) => sum + n, 0) / durations.length
        ).toFixed(2);
        if (
          !route.startsWith("HYBRID") ||
          !durations.length ||
          /Alternative to check|Prevention|Procedure and escalation/.test(reply) ||
          ![
            code,
            service,
            "Possible cause",
            "Previously worked",
            "Failed attempts",
            mean + " minutes",
            "SOP-CU",
          ].every((t) => reply.includes(t))
        )
          throw Error("Incorrect evidence");
        console.log(code, route, service, durations.length, mean);
        means.push(mean);
      }
      for (const [i, question] of [
        "currently top 10 most severe incidents ?",
        "Tell me more about the second one",
        "Show monthly incident trends",
        "Which block has the most recurring incidents and what are the causes and fixes?",
      ].entries()) {
        stage = "planning " + i;
        await page.locator(".compose input").fill(question);
        await page.getByText("Ask", { exact: true }).click();
        const reply = page.locator(".message").nth(4 + i);
        await reply.waitFor({ timeout: 90000 });
        const label = await reply.locator("small").innerText();
        const body = await reply.innerText();
        console.log(stage, label);
        if (
          i === 0 &&
          ((await reply.locator("tbody tr").count()) !== 10 ||
            !body.includes("LIVE-005"))
        )
          throw Error("rank");
        if (
          i === 1 &&
          (!body.includes("LIVE-005") || !body.includes("Library circulation"))
        )
          throw Error("ordinal");
        if (i === 2 && !(await reply.locator(".bar").count()))
          throw Error("trend");
        if (
          i === 3 &&
          (!body.includes("Leading verified causes") ||
            !body.includes("SOP-CU"))
        )
          throw Error("recurrence");
      }
      if (means[0] === means[1])
        throw Error("Unexpected identical fixture means");
    }
  }
} catch (e) {
  console.log("failed", stage, e.name, e.message.split("\n")[0].slice(0, 120));
  process.exitCode = 1;
} finally {
  if (browser) await browser.close();
  if (id) {
    const r = await fetch(url + "/auth/v1/admin/users/" + id, {
      headers,
      method: "DELETE",
    });
    console.log("temporary identity removed", r.ok);
  }
}
