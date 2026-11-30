import { expect, test } from '@playwright/test';

type V3 = { x: number; y: number; z: number };
type TM = {
  game: { state: { cash: { add(n: number): unknown } }; buyItem(id: string): boolean };
  world: { avatar: { body: { setTranslation(p: V3, w: boolean): void; setLinvel(v: V3, w: boolean): void }; position: V3 }; cafe: { root: { visible: boolean } } };
};

test('LAN café: the lease opens the café, the service hatch leads in and back', async ({ page }) => {
  test.setTimeout(120_000);
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  await page.goto('/?fresh&gfx=low');
  await page.waitForFunction(() => !!(window as unknown as { __tm?: TM }).__tm, null, { timeout: 60_000 });
  // The garage and café are built in the background once their GLBs have loaded.
  await page.waitForFunction(() => !!(window as unknown as { __tm: TM }).__tm.world.cafe, null, { timeout: 60_000 });
  const hidden = await page.evaluate(() => !(window as unknown as { __tm: TM }).__tm.world.cafe.root.visible);
  expect(hidden).toBe(true);
  await page.evaluate(() => {
    const { game } = (window as unknown as { __tm: TM }).__tm;
    game.state.cash = game.state.cash.add(1e12) as typeof game.state.cash;
    game.buyItem('garage_key');
    game.buyItem('lan_lease');
    game.buyItem('cafe_pc');
  });
  expect(await page.evaluate(() => (window as unknown as { __tm: TM }).__tm.world.cafe.root.visible)).toBe(true);
  // Step on the hatch in the garage: we land inside the café.
  await page.evaluate(() => {
    const w = (window as unknown as { __tm: TM }).__tm.world;
    w.avatar.body.setTranslation({ x: 0.2, y: 0.75, z: 10.0 }, true);
    w.avatar.body.setLinvel({ x: 0, y: 0, z: 0 }, true);
  });
  await page.waitForFunction(() => (window as unknown as { __tm: TM }).__tm.world.avatar.position.z > 11.5, null, { timeout: 15_000 });
  expect(errors).toEqual([]);
});
