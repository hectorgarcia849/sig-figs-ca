/**
 * How the steps of a <Scrolly> tell it what to show. Each <Step> registers
 * its settings (its attributes, e.g. show="total") in order, and asks which
 * step is the active one, the one being read.
 */
import { getContext, setContext } from 'svelte';

export type StepSettings = Record<string, string>;

interface Steps {
	register: (settings: StepSettings) => number; // returns the step's number, from 0
	active: () => number;
}

const STEPS = Symbol('scrolly steps');

export function provideSteps(steps: Steps): void {
	setContext(STEPS, steps);
}

export function useSteps(): Steps {
	const steps = getContext<Steps | undefined>(STEPS);
	if (!steps) throw new Error('A <Step> must be inside a <Scrolly>.');
	return steps;
}
