/**
 * One diagram that fails to render must not take the diagrams after it down.
 *
 * Mermaid.jsx shows the chart's source when a render throws. It used to do that
 * by swapping its host <div> for the <pre>, which left the host ref null -- so
 * every later chart rendered, arrived, found nowhere to go, and was dropped.
 * One bad diagram in Patterns turned every pattern picked after it into source
 * text, with no error anywhere.
 *
 * The real mermaid cannot lay out a diagram in jsdom (no getBBox), so its
 * render is replaced with one that fails on 'bad' and succeeds on anything
 * else. What is under test is the component, not mermaid.
 *
 *     npm run check:mermaid-fallback
 */

import { readFileSync, rmSync, writeFileSync } from 'node:fs'
import { JSDOM } from 'jsdom'
import { transformWithEsbuild } from 'vite'

const dom = new JSDOM('<!doctype html><html><body><div id="root"></div></body></html>')
globalThis.window = dom.window
globalThis.document = dom.window.document
globalThis.MutationObserver = dom.window.MutationObserver
globalThis.getComputedStyle = dom.window.getComputedStyle
globalThis.IS_REACT_ACT_ENVIRONMENT = true
dom.window.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} })

const mermaid = (await import('mermaid')).default
mermaid.initialize = () => {}
mermaid.render = async (id, chart) => {
  if (chart === 'bad') throw new Error('Parse error on line 1')
  return { svg: `<svg data-chart="${chart}"></svg>` }
}

// The component is JSX; compile it beside itself so its imports resolve.
const src = new URL('../src/components/Mermaid.jsx', import.meta.url)
const tmp = new URL('../src/components/.Mermaid.check.mjs', import.meta.url)
const { code } = await transformWithEsbuild(readFileSync(src, 'utf8'), 'Mermaid.jsx', { jsx: 'automatic' })
writeFileSync(tmp, code)

let fail = 0
try {
  const { default: Mermaid } = await import(tmp.href)
  const { createElement, act } = await import('react')
  const { createRoot } = await import('react-dom/client')
  const root = createRoot(dom.window.document.getElementById('root'))

  const shown = () => {
    const el = dom.window.document.getElementById('root')
    if (el.querySelector('pre:not([hidden])')) return 'source'
    return el.querySelector('div.mmd:not([hidden]) svg')?.getAttribute('data-chart') ?? 'nothing'
  }

  for (const [chart, expect] of [['one', 'one'], ['bad', 'source'], ['two', 'two'], ['three', 'three']]) {
    await act(async () => { root.render(createElement(Mermaid, { chart, id: 'x' })) })
    await act(() => new Promise(r => setTimeout(r, 20)))
    const got = shown()
    if (got !== expect) { console.log(`  FAIL "${chart}" shows ${got}, expected ${expect}`); fail++ }
  }
  await act(async () => root.unmount())
} finally {
  rmSync(tmp)
}

console.log(fail ? `\n${fail} problem(s)` : 'a failed diagram falls back to source, and the next one renders')
process.exit(fail ? 1 : 0)
