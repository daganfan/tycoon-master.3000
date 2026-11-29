<script lang="ts">
  import { onMount } from 'svelte';
  import Icon, { type IconName } from './Icon.svelte';

  let { ondone }: { ondone: () => void } = $props();

  const steps: { icon: IconName; title: string; text: string; keys: string[] }[] = [
    { icon: 'mouse', title: 'Look around', text: 'Move with the keys, look with the mouse. Esc frees the cursor.', keys: ['W', 'A', 'S', 'D'] },
    { icon: 'pc', title: 'Boot the PC', text: 'Walk to the desk and press E. Play the tiny games, then cash out.', keys: ['E'] },
    { icon: 'tidy', title: 'Spend and tidy', text: 'Coins fly to your wallet. Buy upgrades, press X to tidy the room, T for skills.', keys: ['X', 'T'] },
  ];
  let i = $state(0);
  const cur = $derived(steps[i] ?? steps[0]!);

  function next() {
    if (i >= steps.length - 1) ondone();
    else i++;
  }

  onMount(() => {
    // Works while the mouse is captured: Enter/Space = next, Esc = skip. Also auto-advances.
    const key = (e: KeyboardEvent) => {
      if (e.code === 'Enter' || e.code === 'Space') {
        e.preventDefault();
        next();
      } else if (e.code === 'Escape') ondone();
    };
    window.addEventListener('keydown', key);
    const t = setInterval(next, 8000);
    return () => {
      window.removeEventListener('keydown', key);
      clearInterval(t);
    };
  });
</script>

<div class="guide glass" role="status" aria-live="polite" data-testid="guide">
  {#key i}
    <div class="step">
      <span class="ic"><Icon name={cur.icon} size={22} /></span>
      <div>
        <b>{cur.title}</b>
        <p>{cur.text}</p>
      </div>
      <span class="ks">{#each cur.keys as k (k)}<kbd class="key">{k}</kbd>{/each}</span>
    </div>
  {/key}
  <div class="foot">
    <span class="dots">{#each steps as _, n (n)}<i class:on={n === i}></i>{/each}</span>
    <button onclick={ondone}>Skip</button>
    <button class="primary" onclick={next}>{i === steps.length - 1 ? 'Got it' : 'Next'} <kbd class="key">Enter</kbd></button>
  </div>
</div>

<style>
  .guide {
    position: fixed;
    left: 50%;
    bottom: 140px;
    translate: -50% 0;
    width: min(440px, calc(100vw - 32px));
    padding: 14px 16px;
    border-radius: 18px;
    display: grid;
    gap: 12px;
    z-index: 20;
    animation: spring-in 0.5s var(--ease-spring) both;
  }
  .step { display: grid; grid-template-columns: auto 1fr auto; gap: 12px; align-items: center; animation: spring-in 0.35s var(--ease-out) both; }
  .ic { display: grid; place-items: center; width: 40px; height: 40px; border-radius: 12px; background: rgb(245 184 74 / 0.15); color: var(--gold); }
  b { font: 600 16px/1.2 var(--font-display); }
  p { margin: 2px 0 0; font-size: 13.5px; color: var(--muted); line-height: 1.4; }
  .ks { display: flex; gap: 4px; }
  .foot { display: flex; align-items: center; gap: 8px; justify-content: flex-end; }
  .dots { display: flex; gap: 6px; margin-right: auto; }
  .dots i { width: 7px; height: 7px; border-radius: 50%; background: rgb(255 255 255 / 0.22); }
  .dots i.on { background: var(--gold); }
  @media (max-width: 640px) {
    .guide { bottom: 132px; }
  }
  @media (max-width: 480px) {
    .step { grid-template-columns: auto 1fr; }
    .ks { display: none; }
  }
</style>
