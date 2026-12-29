const STORAGE_KEY = 'ai-fridge-theme'

export function resolveTheme(preference, prefersLight) {
  if (preference === 'light' || preference === 'dark') return preference
  return prefersLight ? 'light' : 'dark'
}

export function readTheme() {
  try {
    const saved = localStorage.getItem(STORAGE_KEY)
    return saved === 'light' || saved === 'dark' ? saved : 'system'
  } catch {
    return 'system'
  }
}

export function applyTheme(theme) {
  const next = theme === 'light' ? 'light' : 'dark'
  document.documentElement.dataset.theme = next
  document.documentElement.style.colorScheme = next

  const color = document.querySelector('meta[name="theme-color"]')
  if (color) {
    color.setAttribute('content', next === 'light' ? '#f3f5f3' : '#0b0c0b')
  }

  const scheme = document.querySelector('meta[name="color-scheme"]')
  if (scheme) {
    scheme.setAttribute('content', next)
  }
}

export function writeTheme(preference) {
  try {
    localStorage.setItem(STORAGE_KEY, preference)
  } catch {
    // localStorage может быть недоступен в приватном режиме
  }
}
