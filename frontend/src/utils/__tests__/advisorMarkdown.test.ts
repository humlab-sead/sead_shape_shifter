import { describe, expect, it } from 'vitest'
import { renderAdvisorInline, renderAdvisorMarkdown } from '../advisorMarkdown'

/** Puts the rendered answer in an element, as the browser does when it shows the answer. */
function render(text: string): HTMLElement {
  const element = document.createElement('div')
  element.innerHTML = renderAdvisorMarkdown(text)
  return element
}

describe('renderAdvisorMarkdown', () => {
  it.each([
    ['raw HTML', '<div onclick="steal()"><a href="https://evil.example">x</a></div>'],
    ['a script tag', '<script>steal()</script>'],
    ['an HTML image', 'Text <img src="https://evil.example/?data=1" onerror="steal()">'],
    ['an image', '![chart](https://evil.example/?data=1)'],
    ['an image with a reference', '![chart][ref]\n\n[ref]: https://evil.example/?data=1'],
    ['a link', '[guide](https://evil.example/?data=1)'],
    ['a link with a reference', '[guide][ref]\n\n[ref]: https://evil.example/?data=1'],
    ['an address in angle brackets', '<https://evil.example/?data=1>'],
    ['a plain address', 'See https://evil.example/?data=1'],
    ['an image inside a table', '| a |\n|---|\n| ![x](https://evil.example) |'],
    ['a style', '<style>body { background: url(https://evil.example) }</style>'],
  ])('shows %s as text', (_name, text) => {
    const element = render(text)

    expect(element.querySelector('script, img, a, style, iframe, [onclick], [onerror], [src], [href]')).toBeNull()
    expect(element.textContent).toMatch(/evil\.example|steal/)
  })

  it('escapes HTML in code', () => {
    const element = render('```html\n<img src="https://evil.example">\n```\n\n`<script>`')

    expect(element.querySelector('img, script')).toBeNull()
    expect(element.querySelector('pre code')?.textContent).toContain('<img src="https://evil.example">')
  })

  it('renders lists, tables, and code blocks', () => {
    const element = render(
      '1. First\n2. Second\n\n- **Bold**\n\n| Column | Type |\n|---|---:|\n| `site_id` | int |\n\n```yaml\nkeys: [site_name]\n```'
    )

    expect(element.querySelectorAll('ol li')).toHaveLength(2)
    expect(element.querySelector('ul li strong')?.textContent).toBe('Bold')
    expect(element.querySelector('table td code')?.textContent).toBe('site_id')
    expect(element.querySelector('pre code')?.textContent).toBe('keys: [site_name]\n')
  })

  it('keeps a line that looks like a link definition', () => {
    expect(render('[sample]: site_id').textContent).toContain('[sample]: site_id')
  })

  it('renders one line without a paragraph, and just as strictly', () => {
    expect(renderAdvisorInline('Read `sample`: saved configuration')).toBe(
      'Read <code>sample</code>: saved configuration'
    )
    expect(renderAdvisorInline('`<img src=x>` ![x](https://evil.example)')).not.toContain('<img')
  })
})
