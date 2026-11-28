export const arrivalsOnly = { animations: { remain: false, remove: false } }

export function readFastMotion() {
  const theme = getComputedStyle(document.documentElement)
  // The production CSS minifier may serialize 140ms as .14s.
  const time = theme.getPropertyValue('--motion-fast').trim()
  return {
    duration: parseFloat(time) * (time.endsWith('ms') ? 1 : 1000),
    easing: theme.getPropertyValue('--motion-ease').trim(),
  }
}
