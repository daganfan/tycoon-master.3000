<script lang="ts" module>
  export type IconName =
    | 'coin' | 'grind' | 'mogul' | 'chaos' | 'exchange' | 'tree' | 'pc' | 'tidy' | 'users' | 'trophy'
    | 'check' | 'mouse' | 'goal' | 'back' | 'save' | 'copy' | 'download' | 'trash' | 'coffee' | 'info' | 'warn' | 'bag' | 'play' | 'jump' | 'flop' | 'camera' | 'grab';
</script>

<script lang="ts">
  let { name, size = 18 }: { name: IconName; size?: number } = $props();
</script>

<svg class="ico" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">
  {#if name === 'jump'}
    <path d="M12 19V5M6 11l6-6 6 6" />
  {:else if name === 'flop'}
    <circle cx="6" cy="8" r="2" /><path d="M8 9l5 3 5-2M13 12l-2 6M13 12l4 5" />
  {:else if name === 'camera'}
    <path d="M4 8h3l1.5-2h7L17 8h3v11H4z" /><circle cx="12" cy="13" r="3.2" />
  {:else if name === 'grab'}
    <path d="M8 12V6.5a1.5 1.5 0 013 0V11M11 10V5a1.5 1.5 0 013 0v6M14 10.5V7a1.5 1.5 0 013 0v7c0 4-2 6-5 6s-5-2-6-5l-1.5-3a1.5 1.5 0 012.5-1.5L8 13" />
  {:else if name === 'coin'}
    <circle cx="12" cy="12" r="9.5" fill="#f5b84a" stroke="#a8721a" /><circle cx="12" cy="12" r="6.2" stroke="#a8721a" stroke-width="1.5" /><path d="M12 8v8M9.8 10.2c0-1 1-1.5 2.2-1.5s2.2.5 2.2 1.4-1 1.3-2.2 1.6-2.2.7-2.2 1.7 1 1.5 2.2 1.5 2.2-.5 2.2-1.4" stroke="#7a4d0b" stroke-width="1.4" />
  {:else if name === 'grind'}
    <circle cx="12" cy="12" r="9" fill="#2b8f6a" stroke="#5be08a" /><path d="M8 12.5l3 3 5-6" stroke="#eafff1" />
  {:else if name === 'mogul'}
    <circle cx="12" cy="12" r="9" fill="#2a63c9" stroke="#7fb0ff" /><path d="M8 16V9l4 4 4-4v7" stroke="#eaf2ff" />
  {:else if name === 'chaos'}
    <circle cx="12" cy="12" r="9" fill="#d9631e" stroke="#ffb27a" /><path d="M13 6l-4.5 7H12l-1 5 4.5-7H12z" fill="#fff2dc" stroke="#fff2dc" stroke-width="1" />
  {:else if name === 'exchange'}
    <path d="M4 8h14l-3-3M20 16H6l3 3" />
  {:else if name === 'tree'}
    <circle cx="12" cy="5" r="2.2" /><circle cx="5.5" cy="18" r="2.2" /><circle cx="18.5" cy="18" r="2.2" /><path d="M12 7.2V12M12 12l-5 4M12 12l5 4" />
  {:else if name === 'pc'}
    <rect x="3" y="4" width="18" height="12" rx="2" /><path d="M8 20h8M12 16v4" />
  {:else if name === 'tidy'}
    <path d="M12 3v7M9 10h6l1.5 4h-9zM7.5 14L6 21M12 14v7M16.5 14L18 21" />
  {:else if name === 'users'}
    <circle cx="9" cy="8" r="3.2" /><path d="M3 20c0-3.3 2.7-5.5 6-5.5s6 2.2 6 5.5M16 5.2a3.2 3.2 0 010 6M18 14.8c2 .7 3 2.4 3 5.2" />
  {:else if name === 'trophy'}
    <path d="M8 4h8v5a4 4 0 01-8 0zM8 6H4.5c0 3 1.2 4.5 3.5 5M16 6h3.5c0 3-1.2 4.5-3.5 5M12 13v4M8.5 20h7M10 17h4" />
  {:else if name === 'check'}
    <path d="M5 12.5l4.5 4.5L19 7" />
  {:else if name === 'mouse'}
    <rect x="6.5" y="3" width="11" height="18" rx="5.5" /><path d="M12 7v4" />
  {:else if name === 'goal'}
    <circle cx="12" cy="12" r="9" /><circle cx="12" cy="12" r="4.5" /><circle cx="12" cy="12" r="1" fill="currentColor" />
  {:else if name === 'back'}
    <path d="M10 6l-6 6 6 6M4 12h16" />
  {:else if name === 'save'}
    <path d="M5 4h11l3 3v13H5zM8 4v5h7V4M8 20v-6h8v6" />
  {:else if name === 'copy'}
    <rect x="8" y="8" width="12" height="12" rx="2" /><path d="M16 8V5a1 1 0 00-1-1H5a1 1 0 00-1 1v10a1 1 0 001 1h3" />
  {:else if name === 'download'}
    <path d="M12 4v11M7 11l5 5 5-5M5 20h14" />
  {:else if name === 'trash'}
    <path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v6M14 11v6" />
  {:else if name === 'coffee'}
    <path d="M5 9h11v6a4 4 0 01-4 4H9a4 4 0 01-4-4zM16 10h2a2.5 2.5 0 010 5h-2M8 3v3M12 3v3" />
  {:else if name === 'info'}
    <circle cx="12" cy="12" r="9" /><path d="M12 11v6M12 7.5v.5" />
  {:else if name === 'warn'}
    <path d="M12 3l10 18H2zM12 10v5M12 18v.5" />
  {:else if name === 'bag'}
    <path d="M5 8h14l-1 12H6zM9 8V6a3 3 0 016 0v2" />
  {:else if name === 'play'}
    <path d="M8 5l11 7-11 7z" fill="currentColor" />
  {/if}
</svg>

<style>
  .ico {
    flex: none;
    display: block;
  }
</style>
