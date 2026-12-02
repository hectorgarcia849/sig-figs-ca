<script lang="ts">
	// "Spending on": total spending, one of the 10 functions, or a sub-function.
	// Each function is a group in the list, starting with the whole function,
	// followed by its sub-functions.
	import { messages } from '#lib/text/messages.ts';
	import { TOTAL } from '#lib/model/compare.ts';
	import type { GovernmentFunction } from '#lib/model/types.ts';

	let {
		functions,
		value,
		onchange
	}: {
		functions: GovernmentFunction[];
		value: string;
		onchange: (spending: string) => void;
	} = $props();

	const m = messages;
	const id = $props.id();
	const groups = $derived(
		functions
			.filter((each) => each.level === 1)
			.map((parent) => ({
				parent,
				parts: functions.filter((each) => each.parent_id === parent.function_id)
			}))
	);
</script>

<div class="spending">
	<label for={id}>{m.comparePage.spendingOn}</label>
	<select {id} {value} onchange={(event) => onchange(event.currentTarget.value)}>
		<option value={TOTAL}>{m.comparePage.total}</option>
		{#each groups as { parent, parts } (parent.function_id)}
			<optgroup label={parent.name_en}>
				<option value={parent.function_id}>{m.comparePage.wholeFunction(parent.name_en)}</option>
				{#each parts as part (part.function_id)}
					<option value={part.function_id}>{part.name_en}</option>
				{/each}
			</optgroup>
		{/each}
	</select>
</div>

<style>
	.spending {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: var(--space-s);
		padding: var(--space-s) 0;
	}

	label {
		font-weight: 600;
	}

	select {
		font: inherit;
		max-width: 100%;
		padding: var(--space-xs) var(--space-s);
	}
</style>
