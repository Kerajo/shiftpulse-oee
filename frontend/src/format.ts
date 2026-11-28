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
const plantTime = (value: string | number) => new Date(new Date(value).getTime() + 5 * 60 * 60 * 1000)
export const date = (value: string) => localDate.format(plantTime(value))
export const time = (value: string | number, seconds = false) => (seconds ? localSeconds : localTime).format(plantTime(value))
export const range = (start: string, end: string) => `${time(start)}–${time(end)}`
