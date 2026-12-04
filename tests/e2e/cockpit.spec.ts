import { expect, test } from "@playwright/test";

const VIEWPORTS = [
  { name: "1920x1080", width: 1920, height: 1080 },
  { name: "1600x900", width: 1600, height: 900 },
  { name: "1366x768", width: 1366, height: 768 },
  { name: "1280x720", width: 1280, height: 720 },
  { name: "1024x600", width: 1024, height: 600 },
  { name: "800x480", width: 800, height: 480 },
];

function rectsOverlap(
  a: { left: number; right: number; top: number; bottom: number },
  b: { left: number; right: number; top: number; bottom: number },
) {
  return (
    a.left < b.right - 1 &&
    a.right > b.left + 1 &&
    a.top < b.bottom - 1 &&
    a.bottom > b.top + 1
  );
}

for (const vp of VIEWPORTS) {
  test(`main dashboard fits ${vp.name} with aligned boundaries and non-overlapping map overlays`, async ({
    page,
  }) => {
    await page.setViewportSize({ width: vp.width, height: vp.height });
    await page.goto("/?demo=1");

    await expect(page.getByTestId("cockpit-shell")).toBeVisible();
    await expect(page.getByTestId("demo-badge")).toHaveCount(0);
    await expect(page.getByTestId("speedometer-panel")).toBeVisible();
    await expect(page.getByTestId("accel-vertical-bar")).toBeVisible();
    await expect(page.getByTestId("navigation-map-panel")).toBeVisible();
    await expect(page.getByTestId("vehicle-diagnostics-row")).toBeVisible();
    await expect(page.getByTestId("media-bar")).toBeVisible();

    const overflow = await page.evaluate(() => ({
      scrollH: document.documentElement.scrollHeight,
      clientH: document.documentElement.clientHeight,
      scrollW: document.documentElement.scrollWidth,
      clientW: document.documentElement.clientWidth,
    }));
    expect(overflow.scrollH).toBeLessThanOrEqual(overflow.clientH + 1);
    expect(overflow.scrollW).toBeLessThanOrEqual(overflow.clientW + 1);

    const speedBox = await page.getByTestId("speedometer-panel").boundingBox();
    const diagBox = await page.getByTestId("vehicle-diagnostics-row").boundingBox();
    const mapBox = await page.getByTestId("navigation-map-panel").boundingBox();
    const gaugeBox = await page.getByTestId("speedometer-gauge-container").boundingBox();

    expect(speedBox && diagBox && mapBox && gaugeBox).toBeTruthy();
    if (speedBox && diagBox && mapBox && gaugeBox) {
      // Top and bottom boundaries of left column and right map must align
      expect(Math.abs(speedBox.y - mapBox.y)).toBeLessThanOrEqual(2);
      expect(
        Math.abs(diagBox.y + diagBox.height - (mapBox.y + mapBox.height)),
      ).toBeLessThanOrEqual(2);
      // Dominant speedometer occupies substantial height
      expect(gaugeBox.height).toBeGreaterThanOrEqual(speedBox.height * 0.65);
    }

    // Map overlays must not overlap
    const maneuverBox = await page.getByTestId("maneuver-overlay").boundingBox();
    const controlsBox = await page.getByTestId("map-controls-region").boundingBox();
    const summaryBox = await page.getByTestId("route-summary-bar").boundingBox();

    if (maneuverBox && controlsBox && summaryBox) {
      const toRect = (r: { x: number; y: number; width: number; height: number }) => ({
        left: r.x,
        right: r.x + r.width,
        top: r.y,
        bottom: r.y + r.height,
      });
      expect(rectsOverlap(toRect(maneuverBox), toRect(controlsBox))).toBe(false);
      expect(rectsOverlap(toRect(maneuverBox), toRect(summaryBox))).toBe(false);
      expect(rectsOverlap(toRect(controlsBox), toRect(summaryBox))).toBe(false);
    }
  });
}

test("lane guidance ordering, transparent maneuver glass, secondary views, and expansion", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.goto("/?demo=1");

  // Leftmost lane is active left turn in demo data
  const lanes = page.locator('[data-testid="lane-guidance-row"] svg');
  await expect(lanes).toHaveCount(3);
  await expect(lanes.nth(0)).toHaveAttribute("data-lane-active", "true");
  await expect(lanes.nth(0)).toHaveAttribute("data-lane-directions", "left");

  // Maneuver background has alpha < 1 (transparent glass)
  const bg = await page
    .getByTestId("maneuver-overlay")
    .evaluate((el) => getComputedStyle(el).backgroundColor);
  expect(bg).toContain("rgba");

  // Secondary views
  await page.getByTestId("nav-notifications-btn").click();
  await expect(page.getByTestId("notifications-view")).toBeVisible();
  await page.getByTestId("top-back-button").click();

  await page.getByTestId("nav-alerts-btn").click();
  await expect(page.getByTestId("vehicle-alerts-view")).toBeVisible();
  await page.getByTestId("top-back-button").click();

  await page.getByTestId("nav-settings-btn").click();
  await expect(page.getByTestId("settings-view")).toBeVisible();
  await page.getByTestId("theme-light-btn").click();
  await expect(page.locator("html")).toHaveClass(/light/);
  await page.getByTestId("theme-dark-btn").click();
  await page.getByTestId("top-back-button").click();

  // Map expansion & collapse
  await page.getByTestId("toggle-expand-map-btn").click();
  await expect(page.getByTestId("navigation-map-panel")).toHaveAttribute(
    "data-expanded",
    "true",
  );
  await page.getByTestId("collapse-map-btn").click();

  // Media expansion & collapse
  await page.getByTestId("expand-media-btn").click();
  await expect(page.getByTestId("expanded-media-view")).toBeVisible();
  await page.getByTestId("close-expanded-media-btn").click();

  // Stopping active navigation hides maneuver & nav-only controls on main dashboard
  await page.getByTestId("nav-stop-btn").click();
  await expect(page.getByTestId("maneuver-overlay")).toHaveCount(0);
  await expect(page.getByTestId("nav-stop-btn")).toHaveCount(0);
  await expect(page.getByTestId("nav-mute-btn")).toHaveCount(0);
  await expect(page.getByTestId("map-zoom-in-btn")).toHaveCount(0);
  await expect(page.getByTestId("toggle-expand-map-btn")).toBeVisible();
  await expect(page.getByTestId("route-summary-bar")).toContainText(
    "No active navigation",
  );

  // Expanded inactive map keeps zoom/recenter/orientation and distinct close button
  await page.getByTestId("toggle-expand-map-btn").click();
  await expect(page.getByTestId("map-zoom-in-btn")).toBeVisible();
  await page.getByTestId("collapse-map-btn").click();
});
