"""The one style sheet: system fonts, no outside assets."""

CSS = """\
:root {
  --paper: #f5f2ea; --card: #fffdf8; --ink: #17211f; --soft: #4d5a57; --line: #d8d2c3;
  --accent: #0d5a48; --ted: #1d4e80; --bzp: #94460f; --eu: #55409a;
  --serif: "Iowan Old Style", "Palatino Linotype", Palatino, "Noto Serif", Georgia, serif;
  --sans: system-ui, -apple-system, "Segoe UI", Roboto, "Noto Sans", sans-serif;
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--paper); color: var(--ink); font: 1rem/1.55 var(--sans);
  overflow-wrap: break-word; }
a { color: var(--accent); text-underline-offset: .18em; }
a:hover { text-decoration-thickness: 2px; }
:focus-visible { outline: 3px solid #b8720a; outline-offset: 2px; }
.wrap { max-width: 62rem; margin: 0 auto; padding: 0 1.1rem; }
.skip { position: absolute; left: -999rem; }
.skip:focus { left: .5rem; top: .5rem; background: var(--card); padding: .5rem 1rem; z-index: 1; }
header { border-top: 6px solid var(--accent); border-bottom: 1px solid var(--line);
  background: var(--card); }
header .wrap { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between;
  gap: .25rem 1.5rem; padding-top: .6rem; padding-bottom: .6rem; }
.brand { font: 700 1.25rem var(--serif); color: var(--ink); text-decoration: none; }
nav ul { display: flex; flex-wrap: wrap; gap: 0 1.1rem; list-style: none; margin: 0; padding: 0; }
nav a { display: inline-block; padding: .4rem 0; }
header nav a { color: var(--ink); text-decoration: none; }
header nav a[aria-current] { border-bottom: 3px solid var(--accent); }
main.wrap { padding-top: 1.25rem; padding-bottom: 3rem; }
h1, h2, h3 { font-family: var(--serif); line-height: 1.2; text-wrap: balance; }
h1 { font-size: clamp(1.45rem, 6vw, 2.7rem); margin: 0 0 .75rem; letter-spacing: -.01em; }
h1.long { font-size: clamp(1.15rem, 4.5vw, 2rem); }
h2 { font-size: 1.45rem; margin: 2.75rem 0 .9rem; padding-bottom: .35rem;
  border-bottom: 1px solid var(--line); }
h3 { font-size: 1.05rem; margin: 0 0 .25rem; }
.lead { font-size: 1.15rem; color: var(--soft); max-width: 42rem; }
.kicker { margin: 0 0 .3rem; color: var(--accent); font-weight: 600; }
.search label { display: block; font-weight: 600; margin-bottom: .35rem; }
.search .row { display: flex; gap: .5rem; max-width: 36rem; }
input, button { font: inherit; padding: .65rem .8rem; border-radius: 6px; }
input { flex: 1; min-width: 0; border: 1px solid #77807d; background: #fff; color: var(--ink); }
button { border: 0; background: var(--accent); color: #fff; font-weight: 600; cursor: pointer; }
.ted { --tone: var(--ted); } .bzp { --tone: var(--bzp); } .eu_funds { --tone: var(--eu); }
.krs { --tone: var(--accent); }
select { display: block; width: 100%; font: inherit; padding: .65rem .8rem; border-radius: 6px;
  border: 1px solid #77807d; background: #fff; color: var(--ink); }
.tabs { margin: 1.25rem 0 1rem; border-bottom: 1px solid var(--line); }
.tabs a { padding: .6rem 0; text-decoration: none; }
.tabs a[aria-current] { border-bottom: 3px solid var(--accent); font-weight: 700; }
.filters .row { display: flex; flex-wrap: wrap; gap: .75rem 1rem; max-width: 36rem; }
.filters .row label { flex: 1 1 9rem; font-weight: 600; }
.filters .word { max-width: 36rem; margin-top: .75rem; }
.filters .word label { font-weight: 600; }
.filters .word input { display: block; width: 100%; }
.filters details { margin: .75rem 0; }
.filters summary { padding: .6rem 0; }
.filters details ul { display: grid; gap: 0 1.5rem;
  grid-template-columns: repeat(auto-fill, minmax(min(17rem, 100%), 1fr)); }
.filters li label { display: flex; flex: 1; align-items: center; gap: .6rem; min-height: 2.4rem;
  cursor: pointer; }
.filters li input { flex: none; width: 1.25rem; height: 1.25rem; margin: 0; }
.filters li span { margin-left: auto; color: var(--soft); }
.chips { margin-top: 1rem; }
.chips ul { gap: .5rem; }
.chips a { padding: .45rem .8rem; border: 1px solid var(--line); border-radius: 6px;
  background: var(--card); }
.totals, .charts, .sources { display: grid; gap: 1rem;
  grid-template-columns: repeat(auto-fit, minmax(min(17rem, 100%), 1fr)); }
.total, .chart, .source, .register, .empty { min-width: 0; background: var(--card);
  border: 1px solid var(--line);
  border-radius: 8px; padding: 1rem 1.1rem; }
.sources { grid-template-columns: repeat(auto-fit, minmax(min(25rem, 100%), 1fr)); }
.total, .source, .chart { border-top: 4px solid var(--tone); }
.total h3 { color: var(--tone); }
.figure { font: 700 2.1rem/1.15 var(--serif); margin: .4rem 0; font-variant-numeric: tabular-nums; }
.detail { margin: .2rem 0; font-size: .875rem; color: var(--soft); }
.notes { color: var(--soft); font-size: .925rem; padding-left: 1.1rem; max-width: 48rem; }
.chart { margin: 0; }
figcaption { font-weight: 600; color: var(--tone); }
.plot { display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 0 .5rem;
  margin-top: .9rem; }
.yaxis { display: flex; flex-direction: column; justify-content: space-between; height: 8rem;
  font-size: .75rem; line-height: 1; text-align: right; color: var(--soft); white-space: nowrap; }
svg { display: block; width: 100%; height: 8rem; fill: var(--tone); overflow: visible;
  border-bottom: 1px solid var(--ink); }
line { stroke: var(--line); }
.axis { grid-column: 2; display: flex; justify-content: space-between; margin: .25rem 0 .5rem;
  font-size: .8rem; color: var(--soft); }
summary { cursor: pointer; padding: .3rem 0; }
.charts + details { margin-top: .5rem; }
details ul { list-style: none; padding: 0; margin: 0; font-variant-numeric: tabular-nums; }
details li, .ranking li { display: flex; justify-content: space-between; gap: 1rem;
  padding: .3rem 0; border-bottom: 1px solid var(--line); }
.ranking { padding: 0; list-style: none; }
.ranking span { white-space: nowrap; color: var(--soft); }
.said { max-width: 46rem; }
h3.list { margin-top: 1.2rem; }
.cmp { width: 100%; border-collapse: collapse; background: var(--card);
  border: 1px solid var(--line); }
.cmp th, .cmp td { padding: .6rem .8rem; border-bottom: 1px solid var(--line); text-align: left;
  vertical-align: top; }
.cmp thead th { font-size: .8rem; color: var(--soft); font-weight: 600; }
.cmp .n { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
.cmp td.own { font-weight: 700; font-size: 1.15rem; }
.cmp tbody th { font-weight: 600; }
.cmp tbody th small { display: block; font-weight: 400; color: var(--soft); }
.cmp .sub th { padding-left: 1.8rem; font-weight: 400; }
.cmp .sub td.own { font-size: 1rem; }
.records { list-style: none; padding: 0; margin: 1rem 0; }
.record { display: flex; flex-wrap: wrap; justify-content: space-between; gap: .35rem 1.5rem;
  background: var(--card); border: 1px solid var(--line);
  border-left: 4px solid var(--tone, var(--accent));
  border-radius: 6px; padding: .8rem 1rem; margin-bottom: .6rem; }
.record > div:first-child { flex: 1 1 20rem; min-width: 0; }
.record h3 { font: 600 1rem/1.35 var(--sans); }
.amount { margin: 0; font-weight: 700; font-size: 1.1rem; font-variant-numeric: tabular-nums; }
.status { margin: 0; font-size: .85rem; color: var(--soft); max-width: 16rem; }
.facts { display: flex; flex-wrap: wrap; gap: .1rem .9rem; margin: .25rem 0 0; font-size: .875rem;
  color: var(--soft); width: 100%; }
/* A flex or grid item is as wide as its longest word unless the word may break anywhere. */
.record h3, .facts, .ranking a, .register dd, .chips a { overflow-wrap: anywhere; }
/* An amount wraps at a space or not at all, never inside its number or currency. */
.figure, .amount, .charts li { overflow-wrap: normal; }
/* Inline, so that the text after a link of two lines goes on in its last line. */
.facts a { padding: .25rem 0; }
dl { margin: 0; }
.register { display: grid; gap: .8rem 1.5rem;
  grid-template-columns: repeat(auto-fit, minmax(min(14rem, 100%), 1fr)); }
dt { font-size: .8rem; color: var(--soft); }
dd { margin: 0; font-weight: 600; }
.source dl > div { display: flex; justify-content: space-between; gap: 1rem; padding: .3rem 0;
  border-bottom: 1px solid var(--line); }
.source dt { flex: 0 0 45%; font-size: .875rem; }
.source dd { flex: 1; min-width: 0; }
.month { background: var(--card); border: 1px solid var(--line);
  border-left: 4px solid var(--tone); border-radius: 6px; padding: .2rem .8rem;
  margin-bottom: .35rem; }
.year > summary { padding: .3rem .8rem; }
.month.bad, .year.bad > summary { background: #fff1cc; }
.quality summary span { margin-left: .9rem; font-size: .875rem; color: var(--soft);
  display: inline-block; }
.month dl { display: grid; gap: 0 1.5rem; margin: .25rem 0 .5rem;
  grid-template-columns: repeat(auto-fill, minmax(min(17rem, 100%), 1fr)); }
.month dl > div { display: flex; justify-content: space-between; gap: 1rem; padding: .2rem 0;
  border-bottom: 1px solid var(--line); }
.month dd { text-align: right; }
.pages { display: flex; flex-wrap: wrap; gap: 1.25rem; align-items: center; }
.pages a { padding: .5rem 0; }
.banner { margin: 0 0 1rem; font-size: .875rem; }
.banner, .warning { background: #fff1cc; border: 1px solid #c99a1e; border-radius: 6px;
  padding: .7rem 1rem; }
.banner { padding: .35rem .75rem; }
.empty { margin: 1rem 0; }
.empty p { margin: .25rem 0; }
blockquote { margin: 0; padding-left: 1rem; border-left: 3px solid var(--line);
  color: var(--soft); }
footer { border-top: 1px solid var(--line); padding: 1.25rem 0 2rem; font-size: .875rem;
  color: var(--soft); }
@media (min-width: 40rem) {
  .record > div:last-child { text-align: right; }
  .record .status { margin-left: auto; }
}
@media (max-width: 40rem) {
  header nav ul { display: grid; grid-template-columns: repeat(3, auto); }
  header nav a { padding: .55rem 0; }
  .totals { gap: .5rem; }
  .total { padding: .5rem .8rem; }
  .total h3 { font-size: .95rem; margin: 0; }
  .figure { font-size: 1.45rem; margin: .1rem 0; }
  .total .detail { margin: 0; font-size: .8rem; }
  .register { grid-template-columns: 1fr 1fr; gap: .4rem .8rem; padding: .7rem .8rem; }
  .register .wide { grid-column: 1 / -1; }
  h2 { margin-top: 1.75rem; }
  /* Four columns do not fit a phone: the label takes its own line above the three figures, and
     each figure names its column, as the head would scroll away. */
  .cmp, .cmp tbody { display: block; }
  .cmp thead { display: none; }
  .cmp tr { display: grid; grid-template-columns: minmax(0, 3fr) repeat(2, minmax(0, 4fr));
    border-bottom: 1px solid var(--line); }
  .cmp th, .cmp td { border: 0; padding: .3rem .6rem; }
  .cmp tr > th:first-child { grid-column: 1 / -1; }
  .cmp .n { text-align: left; white-space: normal; }
  .cmp td::before { content: attr(data-label); display: block; font-size: .75rem;
    font-weight: 400; color: var(--soft); }
  .cmp .sub th { padding-left: 1.4rem; }
}
"""
