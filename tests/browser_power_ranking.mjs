import assert from "node:assert/strict";
import { chromium } from "playwright";

const baseUrl = "http://127.0.0.1:8765/rankings.html";
const roster = [
  { tag: "SUNSET", prefix: "LETZ", startgg_player_id: 2168458, supermajor_player_id: "S2168458" },
  { tag: "Glutonny", startgg_player_id: 6122, supermajor_player_id: "S6122" }
];

const browser = await chromium.launch({ headless: true });
try {
  // The calculate action must send the selected roster and parameters to the API.
  {
    const page = await browser.newPage();
    let requestBody;
    await page.addInitScript(value => {
      localStorage.setItem("smashranking.roster.v1", JSON.stringify(value));
    }, roster);
    await page.route("https://smashranking-api.onrender.com/api/power-rankings/calculate", async route => {
      requestBody = route.request().postDataJSON();
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          schema_version: 1,
          ranking_type: "power_ranking",
          year: 2026,
          rank_profile: "legacy",
          players_count: 2,
          players: [
            { position: 1, tag: "Glutonny", total_score: 120, placement_points: 100, uf_points: 20, events_scored: 4, events_total: 5 },
            { position: 2, tag: "SUNSET", total_score: 95, placement_points: 75, uf_points: 20, events_scored: 3, events_total: 4 }
          ]
        })
      });
    });

    await page.goto(baseUrl);
    await page.getByRole("button", { name: "Calculer le classement" }).click();
    await page.getByText("Classement calculé : 2 joueurs · 2026 · legacy").waitFor();
    assert.deepEqual(requestBody, {
      players: ["SUNSET", "Glutonny"],
      year: 2026,
      rank_profile: "legacy"
    });
    await page.locator("#results").getByText("Glutonny").waitFor();
    await page.locator("#results").getByText("SUNSET").waitFor();
    assert.equal(await page.locator("#resultJson").isEnabled(), true);
    assert.equal(await page.locator("#resultCsv").isEnabled(), true);
    await page.close();
  }

  // Missing server archives must produce a useful message and never show a partial ranking.
  {
    const page = await browser.newPage();
    await page.addInitScript(value => {
      localStorage.setItem("smashranking.roster.v1", JSON.stringify(value));
    }, roster);
    await page.route("https://smashranking-api.onrender.com/api/power-rankings/calculate", route => route.fulfill({
      status: 409,
      contentType: "application/json",
      body: JSON.stringify({
        detail: {
          code: "PLAYER_ARCHIVES_UNAVAILABLE",
          message: "Les archives de résultats ne sont pas disponibles.",
          players: [{ tag: "SUNSET", missing_files: ["event_entrants_2026.json", "supermajor_2026.json"] }]
        }
      })
    }));

    await page.goto(baseUrl);
    await page.getByRole("button", { name: "Calculer le classement" }).click();
    await page.getByText(/SUNSET \(2 fichier\(s\) manquant\(s\)\)/).waitFor();
    assert.equal(await page.locator("#results").innerText(), "");
    assert.equal(await page.locator("#resultJson").isDisabled(), true);
    assert.equal(await page.locator("#resultCsv").isDisabled(), true);
    await page.close();
  }

  console.log("Power Ranking browser tests passed: API request, rendered result, missing-archive handling.");
} finally {
  await browser.close();
}
