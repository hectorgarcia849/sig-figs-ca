<script lang="ts">
	// The measure switch: dollars, adjusted for inflation, per person, share of GDP.
	import { messages } from '#lib/text/messages.ts';
	import { MEASURES, type Measure } from '#lib/model/measures.ts';
	import ChoiceGroup from './ChoiceGroup.svelte';

	let { value, onchange }: { value: Measure; onchange: (measure: Measure) => void } = $props();

	const m = messages;
	const options = $derived(
		MEASURES.map((measure) => ({ value: measure, label: m.measures[measure] }))
	);
</script>

<ChoiceGroup legend={m.measure} name="measure" {options} {value} {onchange} />
