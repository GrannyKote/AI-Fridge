const STORAGE_KEY = 'ai-fridge-theme'

export function resolveTheme(preference, prefersLight) {
  if (preference === 'system') return prefersLight ? 'light' : 'dark'
  return preference === 'dark' ? 'dark' : 'light'
}

export function readTheme() {
  try {
    const saved = localStorage.getItem(STORAGE_KEY)
    return saved === 'dark' || saved === 'system' ? saved : 'light'
  } catch {
    return 'light'
  }
}

export function applyTheme(theme) {
  const next = theme === 'dark' ? 'dark' : 'light'
  document.documentElement.dataset.theme = next
  document.documentElement.style.colorScheme = next

  const color = document.querySelector('meta[name="theme-color"]')
  if (color) {
    color.setAttribute('content', next === 'light' ? '#ffffff' : '#0b0c0b')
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
