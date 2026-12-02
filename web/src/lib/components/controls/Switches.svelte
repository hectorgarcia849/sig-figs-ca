<script lang="ts">
	// The row of switches at the top of a page (measure, year, view, ...).
	// Choices made here apply to every chart on the page.
	import type { Snippet } from 'svelte';

	let { children, note }: { children: Snippet; note?: string } = $props();
</script>

<div class="switches">
	{@render children()}
	{#if note}
		<p class="note">{note}</p>
	{/if}
</div>

<style>
	/* Between two thin rules, like a newspaper's standfirst, rather than in a box. */
	.switches {
		margin: var(--space-m) 0;
		padding: var(--space-s) 0;
		border-top: 1px solid var(--color-rule);
		border-bottom: 1px solid var(--color-rule);
	}

	.note {
		margin: var(--space-xs) 0;
		color: var(--color-muted);
		font-size: 0.875rem;
	}
</style>
