<script lang="ts">
  import { onMount } from 'svelte';
  import { cosmeticById } from '@/content/cosmetics';
  import { netActions as act, netInfo } from '@/net/state';
  import { assessTrade } from '@/sim/social';

  /** Likes and cosmetic trades with the friend whose room you are in (or who is in yours). */
  let { info }: { info: typeof netInfo } = $props();

  let mine = $state<string[]>([]);
  let give = $state('');
  let want = $state('');
  let force = $state(false);
  const verdict = $derived(give && want ? assessTrade(give, want) : null);
  const label = { fair: '✅ Fair trade', lopsided: '⚠️ Lopsided', blocked: '⛔ Very unfair (one side is worth over 2x)' };
  const guest = $derived(info.mode === 'guest');
  const name = (id: string) => cosmeticById(id)?.name ?? id;

  onMount(() => {
    // Your own save is only read here, to list what you could give away.
    void import('@/net/tradeStore')
      .then((m) => m.ownTradables())
      .then((l) => (mine = l))
      .catch(() => {});
  });
</script>

<div class="friends" data-testid="friends">
  <h4>❤️ Friends</h4>
  {#if guest}
    <button onclick={() => act.like()} disabled={info.liked} data-testid="like">
      {info.liked ? '❤️ Liked' : '🤍 Like this room'}
    </button>
    <span class="small">{info.likes} like{info.likes === 1 ? '' : 's'}</span>
    <h4>🔄 Trade skins</h4>
    <select bind:value={give} aria-label="Your skin to give">
      <option value="">You give…</option>
      {#each mine as id (id)}<option value={id}>{name(id)}</option>{/each}
    </select>
    <select bind:value={want} aria-label="Their skin you want">
      <option value="">You get…</option>
      {#each info.goods as id (id)}<option value={id}>{name(id)}</option>{/each}
    </select>
    {#if verdict}<p class="small">{label[verdict.verdict]} · {verdict.give} vs {verdict.get} value</p>{/if}
    {#if verdict?.verdict === 'blocked'}
      <label class="small"><input type="checkbox" bind:checked={force} /> I understand this is unfair and still want to offer it</label>
    {/if}
    <button disabled={!give || !want || (verdict?.verdict === 'blocked' && !force)} onclick={() => act.offer(give, want, force)} data-testid="offer">Send offer</button>
  {:else}
    <span class="small"
      >{info.likes} like{info.likes === 1 ? '' : 's'} on your room. Friends in the room also speed up your garage factory
      (+10% each, up to 5).</span
    >
    {#each info.offers as o (o.id)}
      <div class="offer">
        <b>{o.name}</b> gives {name(o.give)} for your {name(o.want)}
        <span class="small">{label[o.verdict]}</span>
        {#if o.verdict === 'blocked'}
          <button onclick={() => act.answerOffer(o.id, true, true)}>Accept anyway (unfair)</button>
        {:else}
          <button onclick={() => act.answerOffer(o.id, true)}>Accept</button>
        {/if}
        <button onclick={() => act.answerOffer(o.id, false)}>Decline</button>
      </div>
    {/each}
  {/if}
  {#if info.deal}<p class="small">{info.deal}</p>{/if}
</div>

<style>
  .friends {
    margin-top: 8px;
  }
  h4 {
    margin: 8px 0 4px;
  }
  .small {
    font-size: 12px;
    opacity: 0.8;
  }
  select {
    width: 100%;
    margin: 2px 0;
  }
  .offer {
    margin: 4px 0;
    font-size: 13px;
  }
</style>
