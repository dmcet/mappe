import { expect, test } from "@playwright/test";
import { addConfirmedCv, cvSelect, unique } from "./helpers";

// A second server, started with APP_DEMO=1 APP_SEARCH_ONLY=1 (README: Tests). Without its
// address these tests are skipped, so the usual run against one demo server still works.
const baseURL = process.env.E2E_SEARCH_ONLY_URL;

test.describe("job-search-only mode", () => {
  test.skip(!baseURL, "E2E_SEARCH_ONLY_URL is not set");
  test.use({ baseURL });

  test("the search works and no application can be started", async ({ page, request }) => {
    test.setTimeout(150_000);
    const health = await (await request.get("/health")).json();
    expect(health.demo && health.search_only).toBe(true);

    // No applications yet: the start page is the search.
    await page.goto("/");
    await expect(page).toHaveURL(/\/search$/);
    await expect(page.getByText("Job search only: applications are switched off")).toBeVisible();

    const label = unique("E2E search only");
    await addConfirmedCv(page, label);
    await page.locator(".topbar__nav").getByRole("link", { name: "Find jobs" }).click();
    await cvSelect(page).selectOption({ label });
    await expect(page.locator(".chip__toggle[aria-pressed=true]").first()).toBeVisible();
    await page.getByRole("button", { name: "Search", exact: true }).click();

    const hits = page.locator(".hit");
    await expect(hits.first()).toBeVisible({ timeout: 120_000 });
    await expect(hits.first().getByRole("link", { name: "Open listing →" })).toBeVisible();
    await expect(page.getByLabel("apply")).toHaveCount(0);

    const refused = await request.post("/api/runs", {
      data: { cv_id: 1, urls: [], listing_text: "Wir suchen ...", requirements: [] },
    });
    expect(refused.status()).toBe(409);
  });
});
