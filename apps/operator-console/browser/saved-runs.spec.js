import { expect, test } from "@playwright/test";

const id = "8e6cf322-6143-4d10-a279-11824d04b142";
const run = {run_id:id, source_start:"2026-01-01T00:00:00Z", ended_at:"2026-01-01T01:00:00Z", seed:"81", step_ns:1e9, model_version:"test-model", reason:"complete"};
const frame = (tick, value, quality) => ({tick, values:[value], quality:[quality], ts:"2026-01-01T00:00:00Z"});

async function openArchive(page) {
  await page.goto("/");
  await page.getByRole("button", {name:"Run Lab", exact:true}).click();
  await page.getByRole("button", {name:"Browse saved runs"}).click();
}

test("opens a saved run, pages independently, and labels non-good data", async ({page}) => {
  await page.route("http://localhost:8000/**", async route => {
    const url = new URL(route.request().url());
    if (url.pathname === "/simulator/runs") return route.fulfill({json:{enabled:true,runs:[run]}});
    if (url.pathname === `/simulator/runs/${id}`) {
      const start = Number(url.searchParams.get("start_tick"));
      return route.fulfill({json:{run, start_tick:start, has_more:!start, preview_capped:false,
        signals:[["rack-a01","rack_temp_c","C"]], frames: start ? [frame(300, 31, "good")] : [frame(0, 29, "good"), frame(1, 30, "bad")]}});
    }
    return route.abort();
  });
  await openArchive(page);
  await page.getByRole("combobox",{name:"FINALIZED GO RUN"}).selectOption(id);
  await expect(page.getByText("29 °C")).toBeVisible();
  await page.getByRole("button",{name:"Next saved frame"}).click();
  await expect(page.getByText("quality: bad",{exact:false})).toBeVisible();
  await expect(page.getByText("Unavailable",{exact:true})).toBeVisible();
  await page.getByRole("button",{name:"Next window"}).click();
  await expect(page.getByText("#300",{exact:true})).toBeVisible();
  await expect(page.getByRole("button",{name:"Next window"})).toBeDisabled();
  await page.getByRole("button",{name:"Previous window"}).click();
  await expect(page.getByText("#0",{exact:true})).toBeVisible();
  await page.getByRole("button",{name:"Back to reference exercise"}).click();
  await expect(page.getByRole("heading",{name:"Cooling degradation",exact:true})).toBeVisible();
});

test("disconnected archive offers a retry without hiding the reference exercise", async ({page}) => {
  let calls = 0;
  await page.route("http://localhost:8000/**", async route => {
    const url = new URL(route.request().url());
    if (url.pathname !== "/simulator/runs") return route.abort();
    calls++;
    return calls > 1 ? route.fulfill({json:{enabled:false,runs:[]}}) : route.abort();
  });
  await openArchive(page);
  await expect(page.getByRole("alert")).toContainText("Saved runs unavailable");
  await page.getByRole("button",{name:"Refresh saved runs"}).click();
  await expect(page.getByText("The archive is off.",{exact:false})).toBeVisible();
  expect(calls).toBe(2);
});

test("replays a finalized real Go capture through the running FastAPI server", async ({page}) => {
  test.skip(!process.env.M3_LIVE_ARCHIVE_RUN_ID, "Needs a real finalized Go recording and local FastAPI");
  const live = process.env.M3_LIVE_ARCHIVE_RUN_ID;
  await page.route("http://localhost:8000/**", route =>
    new URL(route.request().url()).pathname.startsWith("/simulator/runs") ? route.continue() : route.abort());
  await openArchive(page);
  await page.getByRole("combobox",{name:"FINALIZED GO RUN"}).selectOption(live);
  await expect(page.getByText(live,{exact:true})).toBeVisible();
  await expect(page.getByText("#0",{exact:true})).toBeVisible();
  await page.getByRole("button",{name:"Next saved frame"}).click();
  await expect(page.getByText("#1",{exact:true})).toBeVisible();
  await expect(page.getByText("2026-01-01T00:00:01Z",{exact:true})).toBeVisible();
});
