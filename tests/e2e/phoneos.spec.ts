import { devices, expect, test, type Page } from '@playwright/test';

type Os = { startOpen: boolean; vw: number; vh: number; scale: number; detachPhone(): void };
type World = { focusMain(): void; focus: { os: Os } | null; screens: unknown[]; setFocus(s: unknown): void };
const OUT = process.env.PHONEOS_SHOTS ?? '';
const world = <T>(page: Page, fn: (w: World) => T): Promise<T> => page.evaluate(`(${fn.toString()})(window.__tm.world)`) as Promise<T>;

for (const device of ['iPhone 13', 'iPhone 13 landscape'] as const) {
  test.describe(`phone OS (${device})`, () => {
    const { defaultBrowserType: _b, ...d } = devices[device];
    test.use(d);

    test('PC fills the screen; real touch taps work; text is readable', async ({ page }) => {
      await page.goto('/?fresh&gfx=low');
      await page.waitForFunction(() => !!(window as unknown as { __tm?: unknown }).__tm, null, { timeout: 60_000 });
      const tag = device.includes('landscape') ? 'landscape' : 'portrait';
      await world(page, (w) => w.focusMain());
      await page.waitForTimeout(1500);
      if (OUT) {
        // "before": the old 3D-monitor view (detach the overlay), then back.
        await world(page, (w) => w.focus!.os.detachPhone());
        await page.waitForTimeout(2500);
        await page.screenshot({ path: `${OUT}/before-${tag}.png` });
        await world(page, (w) => w.setFocus(w.screens[0]));
        await page.waitForTimeout(500);
      }
      const overlay = page.getByTestId('phone-os');
      await expect(overlay).toBeVisible();
      const info = () => world(page, (w) => ({ startOpen: w.focus!.os.startOpen, vw: w.focus!.os.vw }));
      const css = (await overlay.locator('canvas').boundingBox())!;
      const k = css.width / (await info()).vw; // CSS px per logical px
      expect(k * 13).toBeGreaterThanOrEqual(14); // smallest body text is ~13 logical px
      expect((await info()).startOpen).toBe(false);
      const tapAt = async (lx: number, ly: number): Promise<void> => {
        const cdp = await page.context().newCDPSession(page);
        const touchPoints = [{ x: css.x + lx * k, y: css.y + ly * k }];
        await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints });
        await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
        await page.waitForTimeout(400);
      };
      const vh = css.height / k;
      // Lock screen: tap "Log in" (real touch), landing on the desktop with a window open.
      await tapAt((css.width / k) / 2, Math.max(0, (vh - 330 * Math.min(1, css.width / k / 480, vh / 400) - 60) / 2) + 320 * Math.min(1, css.width / k / 480, vh / 400));
      expect((await world(page, (w) => (w.focus!.os as unknown as { screen: string }).screen))).toBe('desktop');
      // Real touch on the Start button (bottom-left of the taskbar).
      await tapAt(40, vh - 24);
      if (OUT) await page.screenshot({ path: `${OUT}/after-${tag}.png` });
      expect((await info()).startOpen).toBe(true);
      await page.getByRole('button', { name: 'Step back' }).click();
      await expect(overlay).toHaveCount(0);
    });
  });
}
