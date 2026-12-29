import { useLayoutEffect, useState } from 'react'
import { ThemeContext } from './themeContext.js'
import { applyTheme, readTheme, resolveTheme, writeTheme } from './themeStore.js'

const system = window.matchMedia('(prefers-color-scheme: light)')
applyTheme(resolveTheme(readTheme(), system.matches))

export function ThemeProvider({ children }) {
  const [preference, setPreference] = useState(readTheme)

  function changeTheme(next) {
    writeTheme(next)
    setPreference(next)
  }

  useLayoutEffect(() => {
    const update = () => applyTheme(resolveTheme(preference, system.matches))
    update()
    if (preference !== 'system') return
    system.addEventListener('change', update)
    return () => system.removeEventListener('change', update)
  }, [preference])

  return <ThemeContext.Provider value={{ preference, changeTheme }}>{children}</ThemeContext.Provider>
}
