// Browser checks for the landing page. No account or model quota needed.
import { chromium } from "playwright-core";
const port = Number(process.env.ATLAS_TEST_PORT || 5173);
if (!Number.isInteger(port) || port < 1 || port > 65535) throw Error("Invalid test port");
import assert from "node:assert/strict";
const browser = await chromium.launch({
  channel: "chrome",
  headless: true,
  args: ["--enable-unsafe-swiftshader"],
});
try {
  const page = await browser.newPage({
    viewport: { width: 1440, height: 900 },
    reducedMotion: "reduce",
  });
  await page.goto("http://localhost:" + port);
  await page.locator('.unit canvas[tabindex="0"]').waitFor({ timeout: 15000 });
  assert.doesNotMatch(await page.title(), /demo/i);
  assert.doesNotMatch(
    await page.locator("body").innerText(),
    /demo|drag to rotate/i,
  );
  assert.equal(await page.locator(".turn, .login-foot").count(), 0);
  await page.evaluate(() => document.fonts.ready);
  const unit = page.locator(".unit canvas");
  const original = await unit.screenshot();
  await unit.press("ArrowLeft");
  await page.waitForTimeout(250);
  assert.ok(!original.equals(await unit.screenshot()));
  await unit.press("Home");
  await page.waitForTimeout(250);
  const rect = await unit.boundingBox();
  await page.mouse.move(rect.x + rect.width * 0.35, rect.y + rect.height * 0.5);
  await page.mouse.down();
  await page.mouse.move(rect.x + rect.width * 0.7, rect.y + rect.height * 0.5, {
    steps: 4,
  });
  await page.mouse.up();
  await page.waitForTimeout(250);
  assert.ok(!original.equals(await unit.screenshot()));
  await page.getByLabel("Switch to dark mode").click();
  await page.reload();
  await page.getByLabel("Switch to light mode").click();
  await page.getByRole("button", { name: "Create an account" }).click();
  await page.getByRole("button", { name: "Back to sign in" }).click();
  await page.getByLabel("Show characters").click();
  assert.equal(
    await page.locator("#login-password").getAttribute("type"),
    "text",
  );
  for (const width of [
    320, 375, 390, 540, 700, 701, 820, 961, 1024, 1280, 1536,
  ]) {
    await page.setViewportSize({ width, height: 800 });
    const layout = await page.evaluate(() => [
      document.body.scrollWidth <= innerWidth,
      document.querySelector(".poster-head h1").scrollWidth <=
        document.querySelector(".poster").clientWidth,
    ]);
    assert.deepEqual(layout, [true, true], "width " + width);
  }
  const fallback = await browser.newPage();
  await fallback.addInitScript(() => {
    Object.defineProperty(window, "WebGL2RenderingContext", {
      value: undefined,
    });
  });
  await fallback.goto("http://localhost:" + port);
  await fallback.locator(".unit").waitFor();
  assert.ok(
    await fallback
      .locator(".unit")
      .evaluate((el) =>
        getComputedStyle(el).backgroundImage.includes("atlas-unit.png"),
      ),
  );
  console.log(
    "PASS rotation, keyboard, theme persistence, account form, 11 viewport widths and WebGL fallback",
  );
} finally {
  await browser.close();
}
