/**
 * Renders text from the Advisor's language model.
 *
 * The text is not trusted, because it can repeat text from a project. It must not become HTML, a link, or an image.
 * An image address could send project data to another server as soon as the answer is shown.
 *
 * Do not use the renderer in `useHelp.ts` for this. It allows HTML, for our own documents only.
 */

import MarkdownIt from 'markdown-it'

// Without links, the `reference` rule would only hide lines such as "[sample]: site_id".
const markdown = new MarkdownIt({ html: false, linkify: false }).disable(['image', 'link', 'autolink', 'reference'])

/** Returns safe HTML for an answer. Links, images, and HTML are shown as text. */
export function renderAdvisorMarkdown(text: string): string {
  return markdown.render(text)
}

/** Returns safe HTML for one line of text, such as the label of a source, without a paragraph around it. */
export function renderAdvisorInline(text: string): string {
  return markdown.renderInline(text)
}
