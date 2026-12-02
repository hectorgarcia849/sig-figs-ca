<script lang="ts">
	// The home page's title and subtitle, typed in under the site's name: the
	// title a letter at a time, a short pause, then the subtitle a few letters
	// at a time. Screen readers get the whole text at once. With reduced motion
	// or without JavaScript, the text is simply there.
	let { title, subtitle }: { title: string; subtitle: string } = $props();

	const TICK_MS = 45;
	const PAUSE_TICKS = 12; // between the title and the subtitle
	const SUBTITLE_LETTERS_PER_TICK = 3;

	const done = $derived(
		title.length + PAUSE_TICKS + Math.ceil(subtitle.length / SUBTITLE_LETTERS_PER_TICK)
	);
	let tick = $state(0);

	$effect(() => {
		if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
			tick = done;
			return;
		}
		const timer = setInterval(() => {
			if (tick >= done) clearInterval(timer);
			else tick += 1;
		}, TICK_MS);
		return () => clearInterval(timer);
	});

	const titleCount = $derived(Math.min(tick, title.length));
	const subtitleTicks = $derived(tick - title.length - PAUSE_TICKS);
	const subtitleCount = $derived(
		Math.max(0, Math.min(subtitleTicks * SUBTITLE_LETTERS_PER_TICK, subtitle.length))
	);
</script>

<!-- The text still to come keeps its space (hidden), so nothing moves as it types. -->
<h1 class="title">
	<span class="visually-hidden">{title}</span>
	<span aria-hidden="true"
		>{title.slice(0, titleCount)}{#if subtitleTicks <= 0}<span class="caret"></span>{/if}<span
			class="to-come">{title.slice(titleCount)}</span
		></span
	>
</h1>
<p class="subtitle">
	<span class="visually-hidden">{subtitle}</span>
	<span aria-hidden="true"
		>{subtitle.slice(0, subtitleCount)}{#if subtitleTicks > 0 && tick < done}<span class="caret"
			></span>{/if}<span class="to-come">{subtitle.slice(subtitleCount)}</span></span
	>
</p>

<style>
	.title {
		max-width: 48rem;
		margin: var(--space-m) auto 0;
		font-size: 1.5rem;
		font-style: italic;
		font-weight: 400;
		line-height: 1.3;
		color: var(--color-soft);
	}

	.subtitle {
		max-width: 40rem;
		margin: var(--space-s) auto 0;
		font-size: 0.9375rem;
		line-height: 1.5;
		color: var(--color-muted);
	}

	.to-come {
		visibility: hidden;
	}

	.caret {
		border-right: 2px solid currentColor;
		margin-right: -2px;
		animation: blink 1s steps(1) infinite;
	}

	@keyframes blink {
		50% {
			border-color: transparent;
		}
	}

	/* Without JavaScript (static/theme.js has not marked the page), nothing types. */
	:global(:root:not([data-theme])) .to-come {
		visibility: visible;
	}

	:global(:root:not([data-theme])) .caret {
		display: none;
	}
</style>
