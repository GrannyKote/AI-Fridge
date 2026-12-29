// Never inspect or serialize a browser event, Error, rejection reason or React stack.
export function installErrorMonitor(target = window, now = () => performance.now()) {
  const nextAllowed = new Map()

  async function signal(code) {
    try {
      const time = now()
      if (time < (nextAllowed.get(code) ?? 0)) return
      nextAllowed.set(code, time + 60_000)
      await target.fetch('/api/monitor/frontend', {
        method: 'POST',
        mode: 'same-origin',
        credentials: 'omit',
        referrerPolicy: 'no-referrer',
        redirect: 'error',
        cache: 'no-store',
        keepalive: true,
        headers: { 'X-PD-Error': code },
      })
    } catch {
      // No retries, persistence or nested unhandledrejection if the network is down.
    }
  }

  const runtime = () => signal('runtime')
  const rejection = () => signal('rejection')
  target.addEventListener('error', runtime)
  target.addEventListener('unhandledrejection', rejection)
  return {
    onUncaughtError: () => signal('render'),
    dispose() {
      target.removeEventListener('error', runtime)
      target.removeEventListener('unhandledrejection', rejection)
    },
  }
}
