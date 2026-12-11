import { expect, test } from "@playwright/test";

test.beforeEach(async ({page}) => {
  await page.route("http://localhost:8000/**", r => r.abort());
  await page.goto("/");
});

test("walk on the arrows and turn by dragging without changing selection", async ({page}) => {
  await page.getByRole("button", {name:"3D walkthrough"}).click();
  const stage = page.getByRole("region", {name:"Walkthrough controls"});
  const select = page.getByLabel("Select equipment");
  await expect(stage).toBeFocused();
  const solids = stage.locator("[data-facility-asset]");
  const snapshot = () => solids.evaluateAll(list => list.map(s => s.getAttribute("points")).join("|"));
  const initial = await snapshot();
  await page.keyboard.press("ArrowUp");
  await expect.poll(snapshot).not.toBe(initial);
  const afterWalk = await snapshot();
  await page.keyboard.press("ArrowRight");
  await expect.poll(snapshot).not.toBe(afterWalk);
  const afterStrafe = await snapshot();
  await page.keyboard.press("Shift+ArrowLeft");
  await expect.poll(snapshot).not.toBe(afterStrafe);

  await page.getByRole("button", {name:"Cold aisle", exact:true}).click();
  await expect(stage).toBeFocused();
  await stage.scrollIntoViewIfNeeded();
  const beforeDrag = await snapshot();
  const hit = await stage.evaluate((element) => {
    const b = element.getBoundingClientRect();
    for (let y = b.top + 40; y < Math.min(innerHeight - 10, b.bottom - 15); y += 8)
      for (let x = b.left + 25; x < Math.min(innerWidth - 125, b.right - 125); x += 8) {
        const id = document.elementFromPoint(x, y)?.dataset.facilityAsset;
        if (id && id !== "rack-a01") return {x, y};
      }
    return null;
  });
  expect(hit).not.toBeNull();
  await page.mouse.move(hit.x, hit.y);
  await page.mouse.down();
  await page.mouse.move(hit.x + 95, hit.y, {steps: 12});
  await page.mouse.up();
  await expect.poll(snapshot).not.toBe(beforeDrag);
  await expect(select).toHaveValue("rack-a01");
  await expect(stage).toBeFocused();
  await expect(stage).not.toHaveClass(/is-dragging/);
});

test("layout cabinets are selectable in both views without made-up readings", async ({page}) => {
  const select = page.getByLabel("Select equipment");
  await expect(page.getByRole("button", {name:/Select Layout cabinet/})).toHaveCount(10);
  await page.getByRole("button", {name:"Select Layout cabinet A-1", exact:true}).click();
  await expect(select).toHaveValue("layout-rack-a-1");
  await expect(page.getByText("Layout only. This cabinet has no simulator tags, readings, or alarms.")).toBeVisible();
  await page.getByRole("button", {name:"Find in walkthrough"}).click();
  const stage = page.getByRole("region", {name:"Walkthrough controls"});
  await expect(stage.locator('[data-facility-asset="layout-rack-a-1"]').first()).toBeVisible();
  await select.selectOption("rack-a01");
  await stage.scrollIntoViewIfNeeded();
  const b = await stage.boundingBox();
  await page.mouse.click(b.x + b.width/2, b.y + b.height*0.46);
  await expect(select).toHaveValue("layout-rack-a-1");
  await page.getByRole("button", {name:"Floor plan", exact:true}).click();
  await expect(page.getByRole("button", {name:"Select Layout cabinet A-1", exact:true})).toHaveAttribute("aria-pressed","true");
});

test("touch drag can turn the walkthrough on a phone", async ({browser}) => {
  const context = await browser.newContext({viewport:{width:390,height:844},hasTouch:true,isMobile:true});
  try {
    const page = await context.newPage();
    await page.route("http://localhost:8000/**", r => r.abort());
    await page.goto("/");
    await page.getByRole("button", {name:"3D walkthrough"}).click();
    const stage = page.getByRole("region", {name:"Walkthrough controls"});
    await stage.scrollIntoViewIfNeeded();
    const points = () => stage.locator("[data-facility-asset]").evaluateAll(list => list.map(s => s.getAttribute("points")).join("|"));
    const start = await points();
    const b = await stage.boundingBox();
    const cdp = await context.newCDPSession(page);
    const y = b.y + b.height/2;
    await cdp.send("Input.dispatchTouchEvent", {type:"touchStart", touchPoints:[{x:b.x+100,y}]});
    await cdp.send("Input.dispatchTouchEvent", {type:"touchMove", touchPoints:[{x:b.x+145,y}]});
    await cdp.send("Input.dispatchTouchEvent", {type:"touchMove", touchPoints:[{x:b.x+190,y}]});
    await cdp.send("Input.dispatchTouchEvent", {type:"touchEnd", touchPoints:[]});
    await expect.poll(points).not.toBe(start);
  } finally { await context.close(); }
});
