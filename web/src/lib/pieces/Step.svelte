<script lang="ts">
	// One step of a <Scrolly>: a few sentences, and what the chart shows while
	// they are being read. Every attribute other than the text is passed to the
	// chart, e.g. <Step show="total" marks="2008-09, 2024-25">.
	import type { Snippet } from 'svelte';
	import { useSteps, type StepSettings } from './scrolly.ts';

	let { children, ...settings }: { children?: Snippet } & StepSettings = $props();

	const steps = useSteps();
	// Registered once, in order, while the page is drawn.
	// svelte-ignore state_referenced_locally
	const index = steps.register({ ...settings });
</script>

<div class="step" data-step={index} class:active={steps.active() === index}>
	{@render children?.()}
</div>

<style>
	.step {
		position: relative;
		z-index: 1;
		margin: 0 0 60vh;
		padding: var(--space-m) var(--space-l);
		border: 1px solid var(--color-rule);
		border-radius: var(--radius);
		background: var(--color-background);
		font-family: var(--font-serif);
		font-size: 1.125rem;
		line-height: 1.55;
		color: var(--color-muted);
		transition: color 0.2s;
	}

	.step.active {
		border-color: var(--color-border);
		color: var(--color-text);
	}

	.step :global(p) {
		margin: 0;
	}

	.step:last-child {
		margin-bottom: 30vh;
	}

	@media (prefers-reduced-motion: reduce) {
		.step {
			transition: none;
		}
	}
</style>
