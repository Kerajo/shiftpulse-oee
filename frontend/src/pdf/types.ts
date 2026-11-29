import type { Interval } from '../api'

export interface PdfReport {
  title: string
  meta: string[]
  sections: PdfSection[]
  filename: string
}

export interface PdfSection {
  title: string
  chapter?: string
  text?: string[]
  metrics?: { label: string; value: string }[]
  table?: { headers: string[]; rows: string[][]; widths?: number[] }
  bars?: { label: string; value: number; display: string; color?: string }[]
  timeline?: { start: string; end: string; intervals: Interval[]; ongoing?: boolean }
}
