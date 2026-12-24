import { expect, test, type Page } from "@playwright/test";

async function signIn(page: Page, name: string) {
  await page.goto("/signin");
  await page.getByRole("button", { name: new RegExp(name) }).click();
  await page.waitForURL((url) => url.pathname !== "/signin");
}

/** Types the code shown by the simulated authenticator. */
async function confirmCode(page: Page) {
  const dialog = page.getByRole("dialog", { name: /one-time code/ });
  await dialog.getByRole("button", { name: "Show the code" }).click();
  await dialog.getByRole("button", { name: /Use this code/ }).click();
  await dialog.getByRole("button", { name: "Confirm" }).click();
}

test("four people take a subscription from order to settled", async ({ page }) => {
  await signIn(page, "Priya Nair");
  await page.goto("/products");
  await page.locator("section", { hasText: "Nettlemark Growth Partners IV" }).getByRole("button", { name: "Start a subscription" }).click();
  await page.getByLabel("Investor", { exact: false }).first().selectOption({ label: await page.getByRole("option", { name: /Larkspur Endowment/ }).innerText() });
  await page.getByLabel("Commitment in US dollars").fill("100000");
  await expect(page.getByText("$25,000.00 is due now")).toBeVisible();
  await page.getByLabel(/signed the synthetic/).check();
  await page.getByRole("button", { name: "Create and submit" }).click();
  await page.waitForURL(/transactions\/[0-9a-f-]{36}/);
  const url = page.url();
  await expect(page.getByText("Approval pending").first()).toBeVisible();
  await expect(page.getByRole("button", { name: "Approve" })).toHaveCount(0);

  await signIn(page, "Marcus Bell");
  await page.goto(url);
  await page.getByRole("button", { name: "Approve" }).click();
  await confirmCode(page);
  await expect(page.getByText("Approval recorded")).toBeVisible();

  await signIn(page, "Tomas Lind");
  await page.goto(url);
  await page.getByRole("button", { name: "Release instruction" }).click();
  await confirmCode(page);
  await expect(page.getByText(/^(Settled|Reconciliation pending|Reconciled)$/).first()).toBeVisible();

  await signIn(page, "Grace Okafor");
  await page.goto(url);
  await page.getByRole("tab", { name: /Ledger/ }).click();
  await expect(page.getByText("Fund interests held")).toBeVisible();
  await page.getByRole("tab", { name: "Audit" }).click();
  await expect(page.getByText(/whole chain was checked/)).toBeVisible();
});

test("the assistant cites sources and waits for a person", async ({ page }) => {
  await signIn(page, "Marcus Bell");
  await page.goto("/transactions?state=EXCEPTION");
  await page.getByRole("link", { name: /SUB-/ }).first().click();
  await page.getByRole("link", { name: "Ask the assistant" }).click();
  await expect(page.getByText("Advice, not a system decision")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Sources" })).toBeVisible();
  await page.getByRole("button", { name: "Accept advice" }).click();
  await expect(page.getByText("You accepted this advice")).toBeVisible();
});

test("a scenario runs from the screen and passes", async ({ page }) => {
  await signIn(page, "Marcus Bell");
  await page.goto("/scenarios");
  await page.getByRole("button", { name: /Insufficient funding/ }).click();
  await page.getByRole("button", { name: /^Run/ }).click();
  await expect(page.getByText(/Passed in/)).toBeVisible();
  await expect(page.getByText("Nothing was posted")).toBeVisible();
});

test("an investor sees a portfolio and no staff screens", async ({ page }) => {
  await signIn(page, "Eleanor Whitfield");
  await expect(page).toHaveURL(/portfolio/);
  await expect(page.getByRole("heading", { name: "Eleanor Whitfield" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Ledger" })).toHaveCount(0);
  await page.goto("/ledger");
  await expect(page.getByText("Your role does not allow this action")).toBeVisible();
});

test("every screen loads without errors on a phone", async ({ page }) => {
  const problems: string[] = [];
  page.on("pageerror", (e) => problems.push(e.message));
  page.on("console", (m) => m.type() === "error" && problems.push(m.text()));
  await page.setViewportSize({ width: 390, height: 844 });
  await signIn(page, "Marcus Bell");
  for (const path of ["/", "/transactions", "/products", "/documents", "/ledger", "/positions", "/reconciliation", "/assistant", "/scenarios", "/operations", "/architecture"]) {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    const extra = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(extra, `${path} scrolls sideways`).toBeLessThanOrEqual(0);
  }
  expect(problems).toEqual([]);
});

test("writes from another site are refused", async ({ request }) => {
  const response = await request.post("/api/bff/transactions", { headers: { origin: "https://elsewhere.example", "sec-fetch-site": "cross-site" }, data: {} });
  expect(response.status()).toBe(403);
});
