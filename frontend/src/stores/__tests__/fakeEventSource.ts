/** Stands in for the browser's EventSource, which jsdom does not have. Tests send the events themselves. */
export class FakeEventSource {
  static all: FakeEventSource[] = []
  static get latest(): FakeEventSource {
    return FakeEventSource.all[FakeEventSource.all.length - 1]!
  }

  onmessage: ((event: { data: string }) => void) | null = null
  onerror: (() => void) | null = null
  closed = false
  url: string

  constructor(url: string) {
    this.url = url
    FakeEventSource.all.push(this)
  }

  send(operation: Record<string, unknown>) {
    this.onmessage?.({ data: JSON.stringify(operation) })
  }

  close() {
    this.closed = true
  }
}
