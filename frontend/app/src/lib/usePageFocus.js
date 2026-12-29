import { useLayoutEffect, useRef } from 'react'

const modal = '[role="dialog"][aria-modal="true"]'
const controls = 'button, a[href], input, select, textarea, summary, [tabindex]'

// Диалоги могут открываться и из шапки, и из строки. Не оставляем доступной
// для Tab нижнюю навигацию или действия фоновой страницы под диалогом.
export function usePageFocus(title) {
  const heading = useRef(null)
  useLayoutEffect(() => {
    document.title = title + ' · ПродуктыДома'
    const page = heading.current.closest('.pantry--list')
    if (!page) return
    let trigger = heading.current
    let dialog = null
    if (!page.querySelector(modal)) trigger.focus({ preventScroll: true })

    function remember(event) {
      if (!event.target.closest(modal)) trigger = event.target
    }

    function update() {
      const next = Array.from(page.querySelectorAll(modal)).at(-1)
      if (next === dialog) return
      const wasOpen = Boolean(dialog)
      dialog = next
      if (dialog && !dialog.contains(document.activeElement)) {
        dialog.tabIndex = -1
        dialog.focus({ preventScroll: true })
      } else if (!dialog && wasOpen) {
        const target = trigger.isConnected && !trigger.disabled ? trigger : heading.current
        target?.focus()
      }
    }

    function trapTab(event) {
      if (!dialog || event.key !== 'Tab' || event.defaultPrevented) return
      const items = Array.from(dialog.querySelectorAll(controls))
        .filter(node => node.tabIndex >= 0 && !node.matches(':disabled') && node.getClientRects().length)
      const index = items.indexOf(document.activeElement)
      if (index < 0 || (event.shiftKey ? index === 0 : index === items.length - 1)) {
        event.preventDefault()
        const target = event.shiftKey ? items.at(-1) : items[0]
        target?.focus()
      }
    }

    const observer = new MutationObserver(update)
    observer.observe(page, { childList: true, subtree: true })
    page.addEventListener('focusin', remember)
    document.addEventListener('keydown', trapTab)
    update()
    return () => {
      observer.disconnect()
      page.removeEventListener('focusin', remember)
      document.removeEventListener('keydown', trapTab)
      document.title = 'ПродуктыДома'
    }
  }, [title])
  return heading
}
