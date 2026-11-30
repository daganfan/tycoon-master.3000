<script lang="ts">
  import './fonts';
  import { onMount } from 'svelte';
  import type { Game } from '@/sim/game';
  import { formatCash, formatNum } from '@/core/num';
  import { QUESTS } from '@/content/quests';
  import { itemById } from '@/content/items';
  import SkillTree from './SkillTree.svelte';
  import Multiplayer from './Multiplayer.svelte';
  import MainMenu from './MainMenu.svelte';
  import Guide from './Guide.svelte';
  import Icon, { type IconName } from './Icon.svelte';
  import { ui } from './store.svelte';
  import { centerOf, fly, reducedMotion, ring, rippleOnPress, stripEmoji, type Pt } from './fx';

  let { game, onReset }: { game: Game; onReset: () => void } = $props();

  let hud = $state({ tidying: false, floor: '', tokens: { grind: 0, mogul: 0, chaos: 0 }, quest: '', questTitle: '', questDone: 0, exchange: '1.00' });
  let toasts = $state<{ id: number; text: string; tone: string; icon: IconName }[]>([]);
  let nextId = 0;
  let guide = $state(false);
  let bump = $state(false);
  let bumpTok = $state<string>('');
  let pressed = $state('');
  const coarse = typeof matchMedia === 'function' && matchMedia('(pointer: coarse)').matches;
  let joyPad: HTMLElement | undefined = $state();
  let joyKnob = $state({ x: 0, y: 0 });
  function joyMove(e: PointerEvent): void {
    if (!joyPad) return;
    const b = joyPad.getBoundingClientRect();
    const R = b.width / 2;
    let x = e.clientX - (b.left + R);
    let y = e.clientY - (b.top + R);
    const m = Math.hypot(x, y);
    if (m > R) {
      x = (x / m) * R;
      y = (y / m) * R;
    }
    joyKnob = { x, y };
    ui.joy?.(Math.abs(y) < R * 0.2 ? 0 : -y / R, Math.abs(x) < R * 0.2 ? 0 : x / R);
  }
  function joyStart(e: PointerEvent): void {
    try {
      (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId);
    } catch {
      /* no capture (synthetic events): moves still arrive while over the pad */
    }
    joyMove(e);
  }
  function joyEnd(): void {
    joyKnob = { x: 0, y: 0 };
    ui.joy?.(0, 0);
  }
  let buy = $state<{ n: number; name: string; icon: string; price: string; count: number } | null>(null);
  let tidied = $state<{ n: number; items: number } | null>(null);
  let cashText = $state('$0');

  let fxLayer: HTMLElement | undefined = $state();
  let walletEl: HTMLElement | undefined = $state();
  const chipEls: Record<string, HTMLElement> = {};
  const reg = (el: HTMLElement, id: string) => {
    chipEls[id] = el;
  };

  const TONE_ICON: Record<string, IconName> = { good: 'check', warn: 'warn', info: 'info', token: 'chaos', grind: 'grind', mogul: 'mogul', chaos: 'chaos', trophy: 'trophy' };
  function toast(text: string, tone: string, icon?: IconName) {
    const id = nextId++;
    toasts = [...toasts.slice(-3), { id, text: stripEmoji(text), tone, icon: icon ?? TONE_ICON[tone] ?? 'info' }];
    setTimeout(() => (toasts = toasts.filter((t) => t.id !== id)), 3500);
  }

  /* ---- wallet count-up: the shown number trails the real one, and waits for flying coins ---- */
  let shown = 0;
  let target = 0;
  let holdUntil = 0;
  let raf = 0;
  let lastFrame = 0;
  let exact = ''; // set when the number is too big to tween
  function renderCash() {
    cashText = exact || formatCash(Math.max(0, shown));
  }
  function step(now: number) {
    raf = 0;
    const dt = Math.min(0.1, (now - lastFrame) / 1000 || 0.016);
    lastFrame = now;
    if (now >= holdUntil) {
      const diff = target - shown;
      shown = Math.abs(diff) < Math.max(0.5, Math.abs(target) * 0.002) ? target : shown + diff * Math.min(1, dt * 7);
    }
    renderCash();
    if (shown !== target || now < holdUntil) raf = requestAnimationFrame(step);
  }
  function syncCash() {
    const c = game.state.cash;
    const n = c.toNumber();
    if (!Number.isFinite(n) || n > 1e15) {
      exact = formatCash(c);
      shown = target = n;
      renderCash();
      return;
    }
    exact = '';
    target = n;
    if (reducedMotion()) {
      shown = n;
      renderCash();
    } else if (!raf && shown !== target) {
      lastFrame = performance.now();
      raf = requestAnimationFrame(step);
    }
  }

  const screenCenter = (): Pt => ({ x: innerWidth / 2, y: innerHeight * 0.62 });
  const lastCash = { at: 0 };
  function cashFly(amount: number) {
    const now = performance.now();
    if (!fxLayer || !walletEl || now - lastCash.at < 350) return;
    lastCash.at = now;
    const n = Math.max(3, Math.min(10, Math.round(3 + Math.log10(Math.max(1, amount)) * 1.5)));
    holdUntil = now + 450 + n * 45;
    fly(fxLayer, 'fx-coin', screenCenter(), centerOf(walletEl), n, () => {
      bump = true;
      setTimeout(() => (bump = false), 130);
    });
  }

  let buyTimer: ReturnType<typeof setTimeout> | undefined;
  let tidyTimer: ReturnType<typeof setTimeout> | undefined;

  onMount(() => {
    const offs = [
      game.bus.on('token', (e) => {
        toast(`+${e.amount} ${e.token.toUpperCase()} token · ${e.reason}`, e.token);
        const chip = chipEls[e.token];
        if (!fxLayer || !chip) return;
        const from = screenCenter();
        ring(fxLayer, from, e.token === 'grind' ? '#5be08a' : e.token === 'mogul' ? '#7fb0ff' : '#ff9a4a');
        fly(fxLayer, `fx-tok fx-tok-${e.token}`, from, centerOf(chip), 1, () => {
          bumpTok = e.token;
          setTimeout(() => (bumpTok = ''), 200);
        }, { ms: 750, lift: 90 });
      }),
      game.bus.on('notify', (e) => {
        if (!ui.focused) toast(e.text, e.tone);
      }),
      game.bus.on('achievement', (e) => toast(`Achievement unlocked: ${e.name}`, 'trophy')),
      game.bus.on('collected', (e) => cashFly(e.amount.toNumber())),
      game.bus.on('payout', (e) => cashFly(e.amount.toNumber())),
      game.bus.on('itemBought', (e) => {
        const def = itemById(e.id);
        if (!def) return;
        const price = Math.ceil(def.baseCost * Math.pow(def.growth, e.count - 1) * game.stat('shop.discount'));
        buy = { n: ++nextId, name: def.name, icon: def.icon, price: formatCash(price), count: e.count };
        clearTimeout(buyTimer);
        buyTimer = setTimeout(() => (buy = null), 2600);
      }),
      game.bus.on('world', (e) => {
        if (e.kind !== 'tidy') return;
        tidied = { n: ++nextId, items: Math.round(e.value ?? 0) };
        clearTimeout(tidyTimer);
        tidyTimer = setTimeout(() => (tidied = null), 2400);
      }),
    ];
    const iv = setInterval(() => {
      const s = game.state;
      const q = game.activeQuest();
      hud = {
        tidying: ui.tidyBusy?.() ?? false,
        floor: s.floorCash.gt(0) ? formatCash(s.floorCash) : '',
        tokens: { grind: s.tokens.grind, mogul: s.tokens.mogul, chaos: s.tokens.chaos },
        quest: q?.text ?? 'All bedroom goals done! The Garage awaits…',
        questTitle: q?.title ?? 'Bedroom complete',
        questDone: s.quests.length,
        exchange: game.exchangeRate().toFixed(2),
      };
      syncCash();
    }, 150);
    syncCash();
    shown = target;
    renderCash();

    const KEYS: Record<string, string> = { KeyE: 'E', KeyG: 'G', KeyX: 'X', KeyV: 'V', KeyT: 'T' };
    const key = (e: KeyboardEvent) => {
      if (e.code === 'KeyT' && !ui.tree && !ui.modal && !ui.menu) ui.tree = true;
      const k = KEYS[e.code];
      if (k && !ui.menu) {
        pressed = k;
        setTimeout(() => pressed === k && (pressed = ''), 160);
      }
    };
    window.addEventListener('keydown', key);
    window.addEventListener('pointerdown', rippleOnPress, true);
    return () => {
      offs.forEach((o) => o());
      clearInterval(iv);
      cancelAnimationFrame(raf);
      clearTimeout(buyTimer);
      clearTimeout(tidyTimer);
      window.removeEventListener('keydown', key);
      window.removeEventListener('pointerdown', rippleOnPress, true);
    };
  });

  let mpOpen = $state(false);
  // Free the mouse whenever a panel needs the cursor.
  $effect(() => {
    if (ui.tree || ui.modal || mpOpen || ui.menu) ui.releasePointer?.();
  });
  let importText = $state('');
  let copied = $state(false);

  function play() {
    ui.menu = false;
    ui.capture?.();
    try {
      if (!localStorage.getItem('tm3000.guide')) guide = true;
    } catch {
      guide = true;
    }
  }
  function endGuide() {
    guide = false;
    try {
      localStorage.setItem('tm3000.guide', '1');
    } catch {
      /* private mode: fine, it just shows again */
    }
  }

  const keyHints: { k: string; label: string }[] = [
    { k: 'E', label: 'Use PC' },
    { k: 'G', label: 'Grab' },
    { k: 'X', label: 'Tidy' },
    { k: 'V', label: 'Camera' },
    { k: 'T', label: 'Skills' },
  ];
</script>

{#if ui.loading}
  <div class="loading" role="status" aria-live="polite" data-testid="loading">
    <svg class="coin" viewBox="0 0 24 24" width="84" height="84" aria-hidden="true">
      <circle cx="12" cy="12" r="10.5" fill="#f5b84a" stroke="#a8721a" stroke-width="1.5" />
      <circle cx="12" cy="12" r="7" fill="none" stroke="#a8721a" stroke-width="1.4" />
      <path d="M12 7.5v9M9.6 10c0-1 1-1.6 2.4-1.6s2.4.6 2.4 1.5-1 1.4-2.4 1.7-2.4.7-2.4 1.8 1 1.6 2.4 1.6 2.4-.6 2.4-1.5" fill="none" stroke="#7a4d0b" stroke-width="1.5" stroke-linecap="round" />
    </svg>
    <h1>Tycoon Master <span>3000</span></h1>
    <div class="bar" aria-hidden="true"><i class:det={ui.loadProgress >= 0} style:width={ui.loadProgress >= 0 ? `${Math.round(ui.loadProgress * 100)}%` : undefined}></i></div>
    <p>{ui.loading}</p>
  </div>
{/if}

<div class="fx" bind:this={fxLayer} aria-hidden="true"></div>

{#if !ui.loading && ui.menu}
  <MainMenu
    onplay={play}
    onmultiplayer={() => {
      ui.menu = false;
      mpOpen = true;
    }}
  />
{/if}

{#if !ui.loading && !ui.menu && !ui.focused}
  <div class="tl" data-testid="hud-cash">
    <div class="wallet glass" class:bump bind:this={walletEl}>
      <Icon name="coin" size={30} />
      <div>
        <small>CASH</small>
        <b data-testid="cash-value">{cashText}</b>
      </div>
    </div>
    {#if hud.floor}<div class="floor glass"><Icon name="coin" size={14} /> {hud.floor} on the floor, go pick it up</div>{/if}
    <div class="tokens">
      <span class="tok glass" class:bump={bumpTok === 'grind'} use:reg={'grind'} title="Grind tokens (manual actions)"><Icon name="grind" size={16} /> {formatNum(hud.tokens.grind)} <small>Grind</small></span>
      <span class="tok glass" class:bump={bumpTok === 'mogul'} use:reg={'mogul'} title="Mogul tokens (game levels)"><Icon name="mogul" size={16} /> {formatNum(hud.tokens.mogul)} <small>Mogul</small></span>
      <span class="tok glass" class:bump={bumpTok === 'chaos'} use:reg={'chaos'} title="Chaos tokens (physics mayhem)"><Icon name="chaos" size={16} /> {formatNum(hud.tokens.chaos)} <small>Chaos</small></span>
      <span class="tok glass dim" title="Exchange rate"><Icon name="exchange" size={16} /> x{hud.exchange}</span>
    </div>
  </div>

  <div class="goal glass" data-testid="quest">
    <span class="k"><Icon name="goal" size={13} /> NEXT GOAL</span>
    <strong>{hud.questTitle}</strong>
    <p>{hud.quest}</p>
    <div class="pbar" role="progressbar" aria-valuemin="0" aria-valuemax={QUESTS.length} aria-valuenow={hud.questDone} aria-label="Goal progress"><i style:width="{Math.min(100, (hud.questDone / QUESTS.length) * 100)}%"></i></div>
  </div>
{/if}

{#if !ui.loading && !ui.menu}
  {#if !ui.focused && !ui.tree}
    <div class="crosshair" class:on={!!ui.aimHint} data-testid="crosshair"></div>
    {#if ui.aimHint}<div class="aim-hint glass" data-testid="aim-hint">{coarse ? ui.aimHint.replace(/R — stand up · /, '').replace(/\b[GE] — /, '') : ui.aimHint}</div>{/if}
    {#if ui.lockable && !ui.locked && !ui.modal && !mpOpen && !guide}
      <div class="click-to-play glass" data-testid="click-to-play">
        <strong><Icon name="mouse" size={20} /> Click to play</strong>
        <span>Mouse looks around · Esc frees the cursor · V switches 1st / 3rd person</span>
      </div>
    {/if}
  {/if}

  {#if ui.hint && !guide}<div class="hint glass">{ui.hint}</div>{/if}

  {#if !ui.focused}
    <div class="keybar glass" aria-label="Keyboard shortcuts">
      {#each keyHints as h (h.k)}
        <span class="slot"><kbd class="key" class:down={pressed === h.k}>{h.k}</kbd>{h.label}</span>
      {/each}
    </div>
  {/if}

  <div class="buttons">
    <button onclick={() => (ui.tree = true)} aria-label="Skills"><Icon name="tree" /><span class="lbl">Skills</span><kbd class="key">T</kbd></button>
    {#if ui.focused}
      <button onclick={() => ui.unfocus?.()} aria-label="Step back"><Icon name="back" /><span class="lbl">Step back</span><kbd class="key">Esc</kbd></button>
    {:else}
      <button onclick={() => ui.focusMain?.()} data-testid="use-pc" aria-label="Use PC"><Icon name="pc" /><span class="lbl">Use PC</span><kbd class="key">E</kbd></button>
      <button onclick={() => ui.tidy?.()} data-testid="tidy" disabled={hud.tidying} aria-label="Tidy up" title="Put all furniture and props back where you last placed them"><Icon name="tidy" /><span class="lbl">{hud.tidying ? 'Tidying…' : 'Tidy up'}</span><kbd class="key">X</kbd></button>
    {/if}
    <button onclick={() => (mpOpen = !mpOpen)} data-testid="mp-button" title="Play with friends" aria-label="Multiplayer"><Icon name="users" /><span class="lbl">Multiplayer</span></button>
  </div>

  {#if coarse && !ui.focused && !ui.tree && !ui.modal && !mpOpen}
    <div
      class="joy"
      data-testid="joystick"
      role="application"
      bind:this={joyPad}
      aria-label="Move"
      onpointerdown={joyStart}
      onpointermove={(e) => e.buttons > 0 || e.pointerType === 'touch' ? joyMove(e) : undefined}
      onpointerup={joyEnd}
      onpointercancel={joyEnd}
    ><i style:translate="{joyKnob.x}px {joyKnob.y}px"></i></div>
  {/if}

  {#if coarse && !ui.focused && !ui.tree && !ui.modal && !mpOpen}
    <div class="acts" data-testid="touch-actions">
      <button data-testid="act-jump" aria-label="Jump" onpointerdown={() => ui.act?.('Space')}><Icon name="jump" size={22} /></button>
      <button data-testid="act-flop" aria-label="Flop" onpointerdown={() => ui.act?.('KeyF')}><Icon name="flop" size={22} /></button>
      <button data-testid="act-camera" aria-label="Switch camera" onpointerdown={() => ui.act?.('KeyV')}><Icon name="camera" size={22} /></button>
      <button data-testid="act-grab" aria-label="Grab or drop" onpointerdown={() => ui.act?.('KeyG')}><Icon name="grab" size={22} /></button>
    </div>
  {/if}

  <Multiplayer bind:open={mpOpen} />

  {#if buy}
    {#key buy.n}
      <div class="buy glass" role="status">
        <span class="thumb">{buy.icon}</span>
        <div>
          <b>{buy.name}</b>
          <small>Purchased · owned {buy.count}</small>
        </div>
        <span class="price">-{buy.price}</span>
      </div>
    {/key}
  {/if}

  {#if tidied}
    {#key tidied.n}
      <div class="tidied glass" role="status">
        <svg viewBox="0 0 24 24" width="26" height="26" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7" fill="none" stroke="#5be08a" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" pathLength="1" /></svg>
        <span>Room tidied{tidied.items ? ` · ${tidied.items} items home` : ''}</span>
      </div>
    {/key}
  {/if}

  {#if guide}<Guide ondone={endGuide} />{/if}

  <div class="toasts" aria-live="polite">
    {#each toasts as t (t.id)}
      <div class="toast glass {t.tone}"><Icon name={t.icon} size={16} /> {t.text}</div>
    {/each}
  </div>
{/if}

{#if ui.tree}
  <SkillTree {game} onclose={() => (ui.tree = false)} />
{/if}

{#if ui.modal}
  <div class="backdrop">
    <div class="modal glass" role="dialog" aria-modal="true">
      {#if ui.modal.kind === 'offline'}
        <h2><Icon name="coffee" size={22} /> While you were away…</h2>
        <p>Your games kept running for <b>{ui.modal.time}</b> (at reduced speed).</p>
        {#if ui.modal.cash}<p>Auto cash-out dumped <b>{ui.modal.cash}</b> on the floor.</p>{:else}<p>Cash out in each game to collect your earnings.</p>{/if}
        <button class="primary" onclick={() => (ui.modal = null)}>Nice</button>
      {:else if ui.modal.kind === 'export'}
        <h2><Icon name="copy" size={22} /> Export save</h2>
        <textarea readonly rows="6">{ui.modal.code}</textarea>
        <div class="row">
          <button
            class="primary"
            onclick={async () => {
              try {
                await navigator.clipboard.writeText(ui.modal?.kind === 'export' ? ui.modal.code : '');
                copied = true;
              } catch {
                copied = false;
              }
            }}>{copied ? 'Copied!' : 'Copy'}</button
          >
          <button onclick={() => ((ui.modal = null), (copied = false))}>Close</button>
        </div>
      {:else if ui.modal.kind === 'import'}
        <h2><Icon name="download" size={22} /> Import save</h2>
        <textarea rows="6" bind:value={importText} placeholder="Paste a save code"></textarea>
        {#if ui.modal.error}<p class="err">{ui.modal.error}</p>{/if}
        <div class="row">
          <button class="primary" onclick={() => ui.modal?.kind === 'import' && ui.modal.onImport(importText)}>Import</button>
          <button onclick={() => (ui.modal = null)}>Cancel</button>
        </div>
      {:else if ui.modal.kind === 'reset'}
        <h2><Icon name="trash" size={22} /> Reset everything?</h2>
        <p>This deletes your save. There is no undo. Mom will be disappointed.</p>
        <div class="row">
          <button class="danger" onclick={onReset}>Yes, reset</button>
          <button onclick={() => (ui.modal = null)}>Cancel</button>
        </div>
      {/if}
    </div>
  </div>
{/if}

<style>
  /* ---- wallet + tokens ---- */
  .tl {
    position: fixed;
    top: 14px;
    left: 14px;
    display: grid;
    gap: 8px;
    justify-items: start;
    z-index: 10;
  }
  .wallet {
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 8px 18px 8px 10px;
    border-radius: 999px;
    transition: transform 0.12s var(--ease-out);
  }
  .wallet.bump { transform: scale(1.07); }
  .wallet small { display: block; font: 500 10px/1 var(--font-display); color: var(--muted); letter-spacing: 0.1em; margin-bottom: 3px; }
  .wallet b { font: 600 24px/1 var(--font-display); font-variant-numeric: tabular-nums; letter-spacing: 0.01em; }
  .floor { display: flex; align-items: center; gap: 6px; padding: 5px 12px; border-radius: 999px; color: var(--gold); font: 500 13px/1.2 var(--font-display); }
  .tokens { display: flex; flex-wrap: wrap; gap: 6px; }
  .tok {
    display: flex;
    align-items: center;
    gap: 6px;
    padding: 5px 11px 5px 7px;
    border-radius: 999px;
    font: 600 14px/1 var(--font-display);
    font-variant-numeric: tabular-nums;
    transition: transform 0.15s var(--ease-spring);
  }
  .tok small { font: 500 11px/1 var(--font-display); color: var(--muted); }
  .tok.bump { transform: scale(1.14); }
  .tok.dim { color: var(--muted); }

  /* ---- next goal ---- */
  .goal {
    position: fixed;
    top: 14px;
    right: 14px;
    width: min(270px, 28vw);
    padding: 12px 14px;
    border-radius: 14px;
    display: grid;
    gap: 6px;
    z-index: 10;
  }
  .goal .k { display: flex; align-items: center; gap: 6px; font: 600 10px/1 var(--font-display); letter-spacing: 0.12em; color: var(--gold); }
  .goal strong { font: 600 15px/1.25 var(--font-display); }
  .goal p { margin: 0; font-size: 13px; line-height: 1.4; color: #d6d0e2; }
  .pbar { height: 4px; border-radius: 2px; background: rgb(255 255 255 / 0.14); overflow: hidden; }
  .pbar i { display: block; height: 100%; min-width: 4%; background: linear-gradient(90deg, var(--gold), #ffd98a); border-radius: 2px; transition: width 0.6s var(--ease-out); }

  /* ---- crosshair, hints ---- */
  .hint {
    position: fixed;
    bottom: 76px;
    left: 50%;
    transform: translateX(-50%);
    padding: 7px 14px;
    border-radius: 999px;
    font: 500 13px/1.2 var(--font-display);
    white-space: nowrap;
    max-width: calc(100vw - 24px);
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .keybar {
    position: fixed;
    bottom: 14px;
    left: 14px;
    display: flex;
    gap: 4px;
    padding: 6px;
    border-radius: 16px;
    z-index: 10;
  }
  .slot {
    display: flex;
    align-items: center;
    gap: 7px;
    padding: 5px 11px 5px 6px;
    border-radius: 11px;
    background: rgb(255 255 255 / 0.05);
    font: 500 13px/1 var(--font-display);
    color: #d6d0e2;
    white-space: nowrap;
  }
  kbd.down { transform: translateY(2px); border-bottom-width: 1px; background: linear-gradient(180deg, var(--gold), #d99a2b); color: var(--gold-ink); }
  .crosshair {
    position: fixed;
    left: 50%;
    top: 50%;
    width: 4px;
    height: 4px;
    margin: -2px 0 0 -2px;
    border-radius: 50%;
    background: #fff;
    box-shadow: 0 0 0 1px #0008;
    pointer-events: none !important; /* #app > * turns pointer events back on */
    transition: width 0.1s, height 0.1s, margin 0.1s;
  }
  .crosshair.on {
    width: 12px;
    height: 12px;
    margin: -6px 0 0 -6px;
    background: transparent;
    border: 2px solid var(--gold);
    box-shadow: 0 0 0 1px #0006;
    box-sizing: border-box;
  }
  .aim-hint {
    position: fixed;
    left: 50%;
    top: calc(50% + 18px);
    transform: translateX(-50%);
    font: 600 13px/1 var(--font-display);
    padding: 5px 11px;
    border-radius: 12px;
    white-space: nowrap;
    pointer-events: none !important;
  }
  .click-to-play {
    position: fixed;
    left: 50%;
    top: 34%;
    transform: translateX(-50%);
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 4px;
    border-radius: 16px;
    padding: 12px 20px;
    pointer-events: none !important;
    text-align: center;
    max-width: calc(100vw - 32px);
  }
  .click-to-play strong { display: flex; align-items: center; gap: 8px; font: 600 20px/1.2 var(--font-display); }
  .click-to-play span { font-size: 13px; color: var(--muted); }

  /* ---- buttons ---- */
  :global(body.phone-os) .buttons { display: none; }
  .buttons {
    position: fixed;
    bottom: 14px;
    right: 14px;
    display: flex;
    gap: 8px;
    z-index: 10;
  }

  .joy {
    position: fixed;
    left: max(18px, env(safe-area-inset-left));
    bottom: max(18px, env(safe-area-inset-bottom));
    width: 112px;
    height: 112px;
    border-radius: 50%;
    background: rgba(13, 12, 17, 0.45);
    border: 1px solid var(--line);
    touch-action: none;
    z-index: 10;
  }
  .acts {
    position: fixed;
    right: max(10px, env(safe-area-inset-right));
    bottom: calc(max(10px, env(safe-area-inset-bottom)) + 54px);
    display: grid;
    grid-template-columns: repeat(2, 48px);
    gap: 8px;
    z-index: 10;
  }
  .acts button {
    width: 48px;
    height: 48px;
    min-height: 48px;
    padding: 0;
    border-radius: 50%;
    display: grid;
    place-items: center;
    background: rgba(13, 12, 17, 0.55);
    border: 1px solid var(--line);
    color: var(--text);
    touch-action: none;
    user-select: none;
    -webkit-user-select: none;
  }
  .acts button:active { background: rgba(255, 255, 255, 0.22); }
  .joy i {
    position: absolute;
    inset: 36px;
    border-radius: 50%;
    background: var(--text);
    opacity: 0.55;
  }

  /* ---- purchase + tidy feedback ---- */
  .buy {
    position: fixed;
    left: 50%;
    top: 42%;
    translate: -50% 0;
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 10px 16px 10px 10px;
    border-radius: 16px;
    animation: spring-in 0.45s var(--ease-spring) both;
    z-index: 15;
  }
  .thumb {
    display: grid;
    place-items: center;
    width: 46px;
    height: 46px;
    font-size: 28px;
    border-radius: 12px;
    background: rgb(245 184 74 / 0.14);
    transform-origin: 50% 100%;
    animation: squash 0.55s var(--ease-out) both;
  }
  .buy b { display: block; font: 600 15px/1.2 var(--font-display); }
  .buy small { color: var(--muted); font-size: 12px; }
  .price {
    padding: 4px 10px;
    border-radius: 999px;
    background: rgb(255 122 107 / 0.16);
    color: var(--red);
    font: 700 14px/1 var(--font-display);
    animation: tag 1.2s var(--ease-out) 0.15s both;
  }
  @keyframes squash {
    0% { transform: translateY(-26px) scale(0.7, 1.25); opacity: 0; }
    45% { transform: translateY(0) scale(1.22, 0.78); opacity: 1; }
    70% { transform: scale(0.94, 1.08); }
    100% { transform: none; }
  }
  @keyframes tag {
    0% { transform: translateY(8px) scale(0.6); opacity: 0; }
    35% { transform: translateY(-4px) scale(1.08); opacity: 1; }
    100% { transform: translateY(-4px); opacity: 1; }
  }
  .tidied {
    position: fixed;
    left: 50%;
    top: 56%;
    translate: -50% 0;
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 10px 18px;
    border-radius: 999px;
    font: 600 15px/1 var(--font-display);
    animation: spring-in 0.45s var(--ease-spring) both;
    z-index: 15;
  }
  .tidied path { stroke-dasharray: 1; stroke-dashoffset: 1; animation: draw 0.4s var(--ease-out) 0.2s forwards; }
  @keyframes draw { to { stroke-dashoffset: 0; } }

  /* ---- toasts ---- */
  .toasts {
    position: fixed;
    top: 150px;
    left: 50%;
    transform: translateX(-50%);
    display: flex;
    flex-direction: column;
    gap: 6px;
    align-items: center;
    pointer-events: none;
    max-width: calc(100vw - 24px);
  }
  .toast {
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 8px 16px;
    border-radius: 999px;
    font: 500 14px/1.25 var(--font-display);
    animation: spring-in 0.35s var(--ease-spring) both;
  }
  .toast.good { border-color: rgb(91 224 138 / 0.5); }
  .toast.warn { border-color: rgb(255 122 107 / 0.55); }
  .toast.trophy { border-color: rgb(245 184 74 / 0.7); color: var(--gold); }
  .toast.grind { border-color: rgb(91 224 138 / 0.5); }
  .toast.mogul { border-color: rgb(127 176 255 / 0.5); }
  .toast.chaos { border-color: rgb(255 154 74 / 0.6); }

  /* ---- effect layer (elements created by fx.ts) ---- */
  .fx { position: fixed; inset: 0; pointer-events: none !important; z-index: 60; overflow: hidden; }
  .fx :global(.fx-coin),
  .fx :global(.fx-tok) {
    position: absolute;
    left: 0;
    top: 0;
    width: 20px;
    height: 20px;
    border-radius: 50%;
    will-change: transform, opacity;
  }
  .fx :global(.fx-coin) { background: radial-gradient(circle at 35% 30%, #ffe3a0, #f5b84a 55%, #a8721a); box-shadow: 0 0 0 2px #7a4d0b inset, 0 2px 6px rgb(0 0 0 / 0.4); }
  .fx :global(.fx-tok-grind) { background: #2b8f6a; box-shadow: 0 0 0 2px #5be08a inset; }
  .fx :global(.fx-tok-mogul) { background: #2a63c9; box-shadow: 0 0 0 2px #7fb0ff inset; }
  .fx :global(.fx-tok-chaos) { background: #d9631e; box-shadow: 0 0 0 2px #ffb27a inset; }
  .fx :global(.fx-ring) { position: absolute; width: 90px; height: 90px; border-radius: 50%; border: 3px solid var(--c, #fff); }

  /* ---- loading ---- */
  .loading {
    position: fixed;
    inset: 0;
    background: radial-gradient(ellipse at 50% 40%, #1b1826, var(--bg) 70%);
    display: grid;
    place-content: center;
    justify-items: center;
    gap: 14px;
    text-align: center;
    padding: 16px;
    z-index: 70;
  }
  .loading h1 { margin: 0; font: 700 clamp(24px, 6vw, 34px)/1.1 var(--font-display); }
  .loading h1 span { color: var(--gold); }
  .loading p { margin: 0; color: var(--muted); font-size: 14px; }
  .coin { animation: spin 1.6s linear infinite; filter: drop-shadow(0 6px 16px rgb(245 184 74 / 0.4)); }
  @keyframes spin { to { transform: rotateY(360deg); } }
  .bar { width: min(240px, 70vw); height: 4px; border-radius: 2px; background: rgb(255 255 255 / 0.12); overflow: hidden; }
  .bar i { display: block; width: 40%; height: 100%; border-radius: 2px; background: linear-gradient(90deg, var(--gold), #ffd98a); animation: slide 1.2s ease-in-out infinite; }
  .bar i.det { animation: none; transition: width 0.2s; }
  @keyframes slide { from { transform: translateX(-100%); } to { transform: translateX(250%); } }

  /* ---- modal ---- */
  .backdrop {
    position: fixed;
    inset: 0;
    background: rgb(5 4 8 / 0.6);
    display: grid;
    place-content: center;
    padding: 16px;
    z-index: 40;
  }
  .modal {
    border-radius: 20px;
    padding: 22px 26px;
    width: min(520px, calc(100vw - 32px));
    animation: spring-in 0.45s var(--ease-spring) both;
  }
  .modal h2 { margin: 0 0 8px; display: flex; align-items: center; gap: 10px; font: 600 22px/1.2 var(--font-display); }
  .modal p { color: #d6d0e2; line-height: 1.5; }
  textarea {
    width: 100%;
    font-family: ui-monospace, Menlo, monospace;
    font-size: 12px;
    background: #0b0a10;
    color: var(--teal);
    border: 1px solid var(--line);
    border-radius: 10px;
    padding: 8px;
    box-sizing: border-box;
  }
  .row { display: flex; gap: 8px; margin-top: 12px; }
  .err { color: var(--red); }

  @media (max-width: 1100px) {
    .keybar { display: none; }
  }

  /* ---- phones ---- */
  @media (max-width: 640px) {
    .tl { top: 10px; left: 10px; }
    .wallet b { font-size: 20px; }
    .tok small { display: none; }
    .goal { top: auto; bottom: 176px; right: 10px; left: 10px; width: auto; padding: 8px 12px; gap: 4px; }
    .goal p { display: none; }
    .keybar, .hint { display: none; }
    .lbl, .buttons :global(kbd) { display: none; }
    .buttons { right: 10px; bottom: 10px; }
    .buttons :global(button) { padding: 0; width: 44px; height: 44px; min-height: 44px; }
    .toasts { top: 126px; }
    .buy { top: 38%; }
    .tidied { top: 52%; }
  }

  /* ---- touch landscape (short screens): icon-only buttons so the joystick has room ---- */
  @media (pointer: coarse) and (max-height: 500px) and (min-width: 641px) {
    .keybar, .hint { display: none; }
    .lbl, .buttons :global(kbd) { display: none; }
    .buttons { right: 14px; bottom: 14px; }
    .buttons :global(button) { padding: 0; width: 44px; height: 44px; min-height: 44px; }
  }
</style>
