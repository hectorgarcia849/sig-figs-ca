---
title: Seventeen years of public spending, per person
summary: Spending by all levels of government in Canada rose by about a fifth after inflation between 2008–09 and 2024–25, with one sharp spike along the way.
date: 2026-12-02
data_note: Figures from Statistics Canada, taken from SigFigs build 20261124-073654. They will not change if Statistics Canada revises them later. Figures for 2024–25 are preliminary, and those for 2023–24 have been revised once.
picture:
  data: spending-per-person.csv
  alt: Stacked area chart of spending per person by purpose from 2008–09 to 2024–25, rising slowly with a sharp spike in 2020–21.
sources:
  - id: statcan-10-10-0005
    name: Statistics Canada, table 10-10-0005-01, Canadian Classification of Functions of Government (CCOFOG) by consolidated government component
    url: https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=1010000501
  - id: statcan-17-10-0009
    name: Statistics Canada, table 17-10-0009-01, Population estimates, quarterly
    url: https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=1710000901
  - id: statcan-18-10-0004
    name: Statistics Canada, table 18-10-0004-01, Consumer Price Index, monthly, not seasonally adjusted
    url: https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=1810000401
---

<script>
	import Scrolly from '#lib/pieces/Scrolly.svelte';
	import StackedArea from '#lib/pieces/StackedArea.svelte';
	import Step from '#lib/pieces/Step.svelte';
	import spending from './data/spending-per-person.csv?raw';
</script>

This story counts the federal government, the provinces and territories, and their municipalities, hospitals, school boards, universities and colleges together. Money one government passes to another is counted once, where it is finally spent.

Every amount is per person and in 2024 dollars, so a dollar in 2008–09 and a dollar in 2024–25 buy the same amount. Scroll to follow the chart.

<Scrolly chart={StackedArea} data={spending} title="Spending per person by purpose, in 2024 dollars" source="statcan-10-10-0005">

<Step show="total" marks="2008-09, 2024-25">

In 2008–09, governments in Canada spent $22,986 for every person living here. By 2024–25 it was $27,625, about a fifth more.

</Step>

<Step show="total" marks="2019-20, 2020-21">

Then came the spike. Spending went from $25,175 per person in 2019–20 to $32,471 in 2020–21, the first year of the pandemic and the highest in the series.

</Step>

<Step show="groups" highlight="Social protection, Economic affairs" marks="2020-21">

Two areas account for about nine-tenths of that jump: social protection, up $3,832 per person, and economic affairs, up $2,762.

</Step>

<Step show="groups" highlight="Health" marks="2008-09, 2024-25">

Health is the steadiest of the large areas. It grew from $5,334 to $6,538 per person, about 23%.

</Step>

<Step show="groups" highlight="Environmental protection" marks="2008-09, 2024-25">

Environmental protection is small, but it grew fastest: from $413 to $956 per person, more than double.

</Step>

<Step show="total" marks="2019-20, 2020-21, 2024-25">

By 2024–25, spending had come down from the 2020–21 peak, but it stayed above its level before the pandemic.

</Step>

</Scrolly>

## What the figures count

They count what governments spend on running programs and paying people, not what they spend building or buying long-lasting things such as roads and buildings. Interest on government debt is counted under general public services.

Crown corporations that sell goods and services, such as Canada Post, are not included.

## Explore the live numbers

[Where the money goes](/where-the-money-goes) shows the same figures, updated with each Statistics Canada release.
