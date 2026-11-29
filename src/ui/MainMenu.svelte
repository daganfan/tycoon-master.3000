<script lang="ts">
  import { onMount } from 'svelte';
  import Icon from './Icon.svelte';

  let { onplay, onmultiplayer }: { onplay: () => void; onmultiplayer: () => void } = $props();
  let playBtn: HTMLButtonElement | undefined = $state();

  onMount(() => {
    document.body.classList.add('menu-open');
    playBtn?.focus();
    return () => document.body.classList.remove('menu-open');
  });
</script>

<div class="menu" role="dialog" aria-modal="true" aria-label="Main menu" data-testid="main-menu">
  <div class="card glass">
    <svg class="mark" viewBox="0 0 24 24" width="56" height="56" aria-hidden="true">
      <circle cx="12" cy="12" r="10.5" fill="#f5b84a" stroke="#a8721a" stroke-width="1.5" />
      <circle cx="12" cy="12" r="7" fill="none" stroke="#a8721a" stroke-width="1.4" />
      <path d="M12 7.5v9M9.6 10c0-1 1-1.6 2.4-1.6s2.4.6 2.4 1.5-1 1.4-2.4 1.7-2.4.7-2.4 1.8 1 1.6 2.4 1.6 2.4-.6 2.4-1.5" fill="none" stroke="#7a4d0b" stroke-width="1.5" stroke-linecap="round" />
    </svg>
    <h1>Tycoon Master <span>3000</span></h1>
    <p class="tag">A tycoon game about playing tycoon games.</p>
    <button class="primary play" bind:this={playBtn} onclick={onplay} data-testid="play"><Icon name="play" size={20} /> Play</button>
    <button class="ghost" onclick={onmultiplayer}><Icon name="users" /> Multiplayer</button>
    <p class="keys"><kbd class="key">WASD</kbd> move <kbd class="key">E</kbd> use PC <kbd class="key">X</kbd> tidy</p>
  </div>
</div>

<style>
  .menu {
    position: fixed;
    inset: 0;
    display: grid;
    place-items: center;
    padding: 16px;
    z-index: 50;
    background: radial-gradient(ellipse at 50% 55%, rgb(13 12 17 / 0.25), rgb(13 12 17 / 0.82) 80%);
  }
  .card {
    display: grid;
    justify-items: center;
    gap: 14px;
    padding: 32px clamp(20px, 6vw, 48px) 26px;
    border-radius: 24px;
    width: min(420px, 100%);
    text-align: center;
    animation: spring-in 0.6s var(--ease-spring) both;
  }
  .mark { filter: drop-shadow(0 6px 14px rgb(245 184 74 / 0.35)); }
  h1 {
    margin: 0;
    font: 700 clamp(26px, 7vw, 38px)/1.1 var(--font-display);
    letter-spacing: -0.01em;
    text-wrap: balance;
  }
  h1 span { color: var(--gold); }
  .tag { margin: 0; color: var(--muted); font-size: 15px; }
  .play { min-height: 52px; width: 100%; font-size: 18px; margin-top: 6px; }
  .ghost { width: 100%; }
  .keys { margin: 4px 0 0; font-size: 13px; color: var(--muted); display: flex; flex-wrap: wrap; gap: 6px 8px; align-items: center; justify-content: center; }
</style>
