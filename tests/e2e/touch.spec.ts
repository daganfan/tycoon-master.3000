import { devices, expect, test, type CDPSession, type Page } from '@playwright/test';

type TM = {
  world: {
    camMode: string;
    avatar: { ragdoll: number; body: { linvel(): { y: number } } };
  };
};
const tm = <T>(page: Page, fn: (t: TM) => T): Promise<T> => page.evaluate(`(${fn.toString()})(window.__tm)`) as Promise<T>;

async function tap(page: Page, cdp: CDPSession, id: string): Promise<void> {
  const b = (await page.getByTestId(id).boundingBox())!;
  const touchPoints = [{ x: b.x + b.width / 2, y: b.y + b.height / 2 }];
  await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints });
  await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
}

type Box = { x: number; y: number; width: number; height: number };
const hit = (a: Box, c: Box): boolean => a.x < c.x + c.width && c.x < a.x + a.width && a.y < c.y + c.height && c.y < a.y + a.height;

for (const device of ['iPhone 13 landscape', 'iPhone 13'] as const) {
  test.describe(`touch action buttons (${device})`, () => {
    const { defaultBrowserType: _b, ...d } = devices[device];
    test.use(d);

    test('real touches: jump, camera, flop; 48px buttons clear of joystick and bottom bar', async ({ page }) => {
      await page.goto('/?fresh&gfx=low');
      await page.waitForFunction(() => !!(window as unknown as { __tm?: TM }).__tm, null, { timeout: 60_000 });
      await expect(page.getByTestId('touch-actions')).toBeVisible();
      const cdp = await page.context().newCDPSession(page);

      const boxes = await Promise.all(['act-jump', 'act-flop', 'act-camera', 'act-grab', 'joystick'].map((id) => page.getByTestId(id).boundingBox()));
      for (const b of boxes.slice(0, 4)) expect([b!.width, b!.height]).toEqual([48, 48]);
      const acts = (await page.getByTestId('touch-actions').boundingBox())!;
      expect(hit(acts, (await page.locator('.buttons').boundingBox())!)).toBe(false);
      expect(hit(acts, boxes[4]!)).toBe(false);
      expect(hit(acts, (await page.getByTestId('quest').boundingBox())!)).toBe(false);

      await page.waitForTimeout(1500);
      let peak = -99;
      await tap(page, cdp, 'act-jump');
      for (let i = 0; i < 20; i++) {
        peak = Math.max(peak, await tm(page, (t) => t.world.avatar.body.linvel().y));
        await page.waitForTimeout(30);
      }
      expect(peak).toBeGreaterThan(0.3); // sampled at software-rendering frame rates, so the true peak is often missed

      expect(await tm(page, (t) => t.world.camMode)).toBe('third');
      await tap(page, cdp, 'act-camera');
      await expect.poll(() => tm(page, (t) => t.world.camMode)).toBe('first');

      await tap(page, cdp, 'act-flop');
      await expect.poll(() => tm(page, (t) => t.world.avatar.ragdoll)).toBeGreaterThan(0);
      await page.screenshot({ path: `test-results/touch-${device.replace(/ /g, '-')}.png` });
    });
  });
}
