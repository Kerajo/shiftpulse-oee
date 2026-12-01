import { Document, HeadingLevel, Packer, Paragraph, Table, TableCell, TableRow, TextRun, WidthType } from 'docx'
import { stateLabels } from '../api'
import { time } from '../format'
import { reportTimeline, type ReportTimeline } from './timelineData'
import type { PdfReport } from './types'

function table(headers: string[], rows: string[][], weights = headers.map(() => 1)) {
  const total = weights.reduce((sum, weight) => sum + weight, 0)
  const columnWidths = weights.map(weight => Math.round(9600 * weight / total))
  return new Table({
    width: { size: 9600, type: WidthType.DXA }, columnWidths,
    margins: { top: 50, bottom: 50, left: 90, right: 90 },
    rows: [headers, ...rows].map((row, index) => new TableRow({
      tableHeader: index === 0,
      children: row.map((text, col) => new TableCell({
        width: { size: columnWidths[col], type: WidthType.DXA },
        shading: index === 0 ? { fill: 'F0F1EF' } : undefined,
        children: [new Paragraph({ spacing: { after: 30 }, children: [new TextRun({ text, bold: index === 0, size: 19 })] })],
      })),
    })),
  })
}

function timelineContent(data: ReportTimeline) {
  const { segments, initialLabel } = reportTimeline(data)
  if (initialLabel !== null) return new Paragraph(initialLabel)
  return table(['Интервал', 'Состояние', 'Длительность'], segments.map(segment => [
    time(segment.start, true) + '–' + time(segment.end, true),
    stateLabels[segment.state] + (segment.ongoing ? ' · продолжается' : ''),
    segment.lengthLabel,
  ]))
}

export async function downloadReport(report: PdfReport) {
  const content: (Paragraph | Table)[] = [
    new Paragraph({ text: report.title, heading: HeadingLevel.TITLE }),
    ...report.meta.map(text => new Paragraph(text)),
  ]
  for (const section of report.sections) {
    if (section.chapter) content.push(new Paragraph({ text: section.chapter, heading: HeadingLevel.HEADING_1, pageBreakBefore: true }))
    content.push(new Paragraph({ text: section.title, heading: HeadingLevel.HEADING_2, keepNext: true }))
    if (section.metrics?.length) content.push(table(['Показатель', 'Значение'], section.metrics.map(m => [m.label, m.value])))
    if (section.timeline) content.push(timelineContent(section.timeline))
    if (section.bars?.length) content.push(table(['Категория', 'Значение'], section.bars.map(b => [b.label, b.display])))
    for (const text of section.text ?? []) content.push(new Paragraph(text))
    if (section.table) content.push(table(section.table.headers, section.table.rows, section.table.widths))
  }
  const doc = new Document({
    creator: 'ShiftPulse', title: report.title,
    styles: { default: { document: { run: { font: 'Calibri', size: 22, color: '252525' }, paragraph: { spacing: { after: 90 } } } } },
    sections: [{ properties: { page: { margin: { left: 1100, right: 1100, top: 1080, bottom: 1080 } } }, children: content }],
  })
  const url = URL.createObjectURL(await Packer.toBlob(doc))
  const link = document.createElement('a')
  link.href = url
  link.download = report.filename.replace(/\.pdf$/i, '.docx')
  link.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 30_000)
}
