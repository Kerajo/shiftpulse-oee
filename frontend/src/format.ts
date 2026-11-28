const localTime = new Intl.DateTimeFormat('ru-RU', {
  timeZone: 'UTC', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
})
const localSeconds = new Intl.DateTimeFormat('ru-RU', {
  timeZone: 'UTC', hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23',
})
const localDate = new Intl.DateTimeFormat('ru-RU', {
  timeZone: 'UTC', day: 'numeric', month: 'long', year: 'numeric',
})
const quantity = new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 2 })
const ratio = new Intl.NumberFormat('ru-RU', { style: 'percent', maximumFractionDigits: 2 })

export const number = (value: number) => quantity.format(value)
export const percent = (value: number) => ratio.format(value)
export const minutes = (seconds: number) => number(seconds / 60)
export function duration(seconds: number) {
  const hours = Math.floor(seconds / 3600)
  const rest = seconds % 3600
  return hours ? hours + ' ч' + (rest ? ' ' + minutes(rest) + ' мин' : '') : minutes(rest) + ' мин'
}
const plantTime = (value: string | number) => new Date(new Date(value).getTime() + 5 * 60 * 60 * 1000)
export const date = (value: string) => localDate.format(plantTime(value))
export const time = (value: string | number, seconds = false) => (seconds ? localSeconds : localTime).format(plantTime(value))
export const range = (start: string, end: string) => `${time(start)}–${time(end)}`

export function displayExplanation(value: string, messages: string[], notes: string[]) {
  const text = value.trim()
  // Both quoted excerpts are already shown as source records next to the explanation.
  const quotes = / Станок: «([^»]+)»\. Мастер: «([^»]+)»\.$/u.exec(text)
  if (quotes && quotes.index > 0
      && messages.some(message => message.includes(quotes[1]))
      && notes.some(note => note.includes(quotes[2]))) {
    return text.slice(0, quotes.index).trimEnd()
  }
  return text
}
