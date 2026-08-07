import { marked } from 'marked'
import katex from 'katex'
import DOMPurify from 'dompurify'

// KaTeX CSS — import once globally
import 'katex/dist/katex.min.css'

/**
 * Escape HTML special chars to prevent XSS when using v-html.
 */
function escapeHtml(str: string): string {
  return str.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;')
}

/**
 * Render LaTeX formulas in a string using KaTeX.
 * Handles display math ($$...$$) and inline math ($...$).
 * Returns HTML string.
 */
function renderLatex(text: string): string {
  // Display math: $$...$$
  text = text.replace(/\$\$([\s\S]+?)\$\$/g, (_match, formula: string) => {
    try {
      return katex.renderToString(formula.trim(), { displayMode: true, throwOnError: false })
    } catch {
      return `<div class="katex-error">$$${escapeHtml(formula)}$$</div>`
    }
  })

  // Inline math: $...$  (but not $$ which was already handled)
  text = text.replace(/(?<!\$)\$(?!\$)(.+?)(?<!\$)\$(?!\$)/g, (_match, formula: string) => {
    try {
      return katex.renderToString(formula.trim(), { displayMode: false, throwOnError: false })
    } catch {
      return `<span class="katex-error">$${escapeHtml(formula)}$</span>`
    }
  })

  return text
}

/**
 * Render markdown text with LaTeX formula support.
 * Returns safe HTML string suitable for v-html.
 */
export function renderMarkdown(text: string): string {
  if (!text) return ''

  // Step 1: Render LaTeX first (before markdown parsing, since markdown
  // may mangle backslashes in formulas). We temporarily replace formulas
  // with placeholders, then restore after markdown.
  const placeholders: string[] = []

  // Protect display math
  let processed = text.replace(/\$\$([\s\S]+?)\$\$/g, (_match, formula: string) => {
    const idx = placeholders.length
    try {
      placeholders.push(katex.renderToString(formula.trim(), { displayMode: true, throwOnError: false }))
    } catch {
      placeholders.push(`<div class="katex-error">$$${escapeHtml(formula)}$$</div>`)
    }
    return `%%KATEX_${idx}%%`
  })

  // Protect inline math
  processed = processed.replace(/\$(.+?)\$/g, (_match, formula: string) => {
    const idx = placeholders.length
    try {
      placeholders.push(katex.renderToString(formula.trim(), { displayMode: false, throwOnError: false }))
    } catch {
      placeholders.push(`<span class="katex-error">$${escapeHtml(formula)}$</span>`)
    }
    return `%%KATEX_${idx}%%`
  })

  // Step 2: Parse markdown
  let html = marked.parse(processed, { async: false, gfm: true }) as string

  // Step 3: Restore KaTeX placeholders
  html = html.replace(/%%KATEX_(\d+)%%/g, (_match, idx: string) => {
    return placeholders[parseInt(idx)] ?? ''
  })

  // Step 4: Sanitize HTML to prevent XSS
  html = DOMPurify.sanitize(html, {
    ADD_TAGS: ['span', 'div'],
    ADD_ATTR: ['class'],
  })

  return html
}
