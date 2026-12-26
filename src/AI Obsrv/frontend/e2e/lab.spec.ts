import { expect, type Page, test } from "@playwright/test";

const SHOTS = process.env.SCREENSHOT_DIR ?? "../docs/screenshots";
const VIEWPORTS = [
  { name: "qhd-2560x1440", width: 2560, height: 1440 },
  { name: "fhd-1920x1080", width: 1920, height: 1080 },
  { name: "laptop-1440x900", width: 1440, height: 900 },
  { name: "mobile-390x844", width: 390, height: 844 },
];
const key = (scenario: string) => `sk-mock-${scenario}-0123456789abcdef`;

async function generate(page: Page, scenario: string) {
  await page.getByLabel("OpenAI API key").fill(key(scenario));
  await page.getByRole("button", { name: "Generate AI Response" }).click();
}

for (const { name, width, height } of VIEWPORTS) {
  test(`looks right at ${name}`, async ({ page }) => {
    const problems: string[] = [];
    page.on("console", (message) => message.type() === "error" && problems.push(message.text()));
    page.on("pageerror", (error) => problems.push(error.message));
    page.on("request", (request) => {
      if (new URL(request.url()).origin !== new URL(page.url() || request.url()).origin && page.url() !== "about:blank")
        problems.push(`external request: ${request.url()}`);
    });

    await page.setViewportSize({ width, height });
    await page.goto("/");
    await expect(page.getByText("You are a customer service assistant")).toBeVisible();
    await page.evaluate(() => document.fonts.ready);
    await page.waitForTimeout(400); // Let the fade-in transitions finish.
    await page.screenshot({ path: `${SHOTS}/${name}-ready.png` });

    await generate(page, "demo");
    await expect(page.getByText("Waiting for the first token")).toBeVisible();
    await page.waitForTimeout(400);
    await page.screenshot({ path: `${SHOTS}/${name}-waiting.png` });
    await expect(page.getByText("Passed")).toBeVisible({ timeout: 15_000 });
    await page.waitForTimeout(400);
    await page.screenshot({ path: `${SHOTS}/${name}-completed.png`, fullPage: true });

    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow).toBeLessThanOrEqual(0);
    expect(problems).toEqual([]);
  });
}

test("explains a rejected key", async ({ page }) => {
  await page.setViewportSize({ width: 2560, height: 1440 });
  await page.goto("/");
  await generate(page, "invalid");
  await expect(page.getByRole("alert")).toContainText("OpenAI rejected this API key");
  await page.waitForTimeout(500);
  await page.screenshot({ path: `${SHOTS}/qhd-2560x1440-error.png` });
});

test("stops a stream and keeps the key out of browser storage and the URL", async ({ page, context }) => {
  await page.goto("/");
  await generate(page, "hang");
  await expect(page.getByRole("status")).toContainText("Streaming");
  await page.getByRole("button", { name: "Stop" }).click();
  await expect(page.getByRole("status")).toContainText("Stopped");
  const stored = await page.evaluate(() => JSON.stringify([{ ...localStorage }, { ...sessionStorage }, location.href]));
  expect(stored).not.toContain("sk-mock");
  expect(await context.cookies()).toEqual([]);
  await page.reload();
  await expect(page.getByLabel("OpenAI API key")).toHaveValue("");
});
