import assert from "node:assert/strict";
import { chromium } from "playwright";

const baseUrl = "http://127.0.0.1:8765/";
const rosterPlayer = {
  tag: "SUNSET",
  prefix: "LETZ",
  country_code: "FR",
  startgg_player_id: "2168458",
  startgg_user_id: "1409462",
  startgg_profile_url: "https://www.start.gg/user/aaba517a",
  supermajor_player_id: "S2168458",
  main_character: "Young Link"
};

const browser = await chromium.launch({ headless: true });
try {
  // 1. Suggestions must fall back to the configured API when the global index fails.
  {
    const page = await browser.newPage();
    let apiCalls = 0;
    await page.route("**/data/player-index.json", route => route.abort());
    await page.route("**/api/players**", async route => {
      apiCalls += 1;
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ players: [rosterPlayer] })
      });
    });
    await page.goto(baseUrl);
    const input = page.locator("#query");
    await input.fill("SUN");
    await page.getByRole("option").filter({ hasText: "SUNSET" }).waitFor();
    assert.match(await page.locator("#searchHint").innerText(), /roster configuré/i);
    await page.getByRole("option").filter({ hasText: "SUNSET" }).click();
    await page.locator("#resultArea").getByText("ROSTER", { exact: true }).waitFor();
    await page.locator("#resultArea").getByRole("heading", { name: /SUNSET/ }).waitFor();
    assert.ok(apiCalls >= 1, "The configured API should be called for suggestions");
    await page.close();
  }

  // 2. The explicit Search button must use the same fallback path.
  {
    const page = await browser.newPage();
    let apiCalls = 0;
    await page.route("**/data/player-index.json", route => route.abort());
    await page.route("**/api/players**", async route => {
      apiCalls += 1;
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ players: [rosterPlayer] })
      });
    });
    await page.goto(baseUrl);
    await page.locator("#resultMeta").filter({ hasText: "Recherche de secours" }).waitFor();
    await page.locator("#query").fill("SUNSET");
    await page.getByRole("button", { name: /Rechercher/ }).click();
    await page.locator("#resultMeta").filter({ hasText: "Recherche de secours" }).waitFor();
    await page.locator("#resultArea").getByText("ROSTER", { exact: true }).waitFor();
    await page.locator("#resultArea").getByRole("heading", { name: /SUNSET/ }).waitFor();
    assert.ok(apiCalls >= 2, "The configured API should serve initial and submitted searches");
    await page.close();
  }

  // 3. When the global index is healthy, it remains the primary source.
  {
    const page = await browser.newPage();
    let apiCalls = 0;
    await page.route("**/data/player-index.json", route => route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        schema_version: 1,
        generated_at: "2026-12-02T00:00:00Z",
        count: 1,
        players: [{ ...rosterPlayer, source: "global_index" }]
      })
    }));
    await page.route("**/api/players**", async route => {
      apiCalls += 1;
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ players: [] })
      });
    });
    await page.goto(baseUrl);
    await page.locator("#resultArea").getByText("INDEX").waitFor();
    assert.equal(apiCalls, 0, "The API fallback must not run when the global index works");
    await page.close();
  }

  console.log("Browser search tests passed: suggestions fallback, submit fallback, global-index priority.");
} finally {
  await browser.close();
}
