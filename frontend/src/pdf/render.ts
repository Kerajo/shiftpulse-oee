import pdfMake from 'pdfmake/build/pdfmake'
import type { Content, TDocumentDefinitions } from 'pdfmake/interfaces'
import { drawTimeline } from './timeline'
import regular from './fonts/Inter_400Regular.ttf?url'
import semibold from './fonts/Inter_600SemiBold.ttf?url'
import type { PdfReport, PdfSection } from './types'

// This module and the two font files are only loaded when a report is downloaded.
pdfMake.setFonts({ Inter: {
  normal: new URL(regular, location.href).href,
  bold: new URL(semibold, location.href).href,
} })

const ink = '#242825'
const muted = '#58615C'
const red = '#B83230'
const pageWidth = 595.28 // A4, in points
const inset = 38
const width = pageWidth - 2 * inset

function metricGrid(items: NonNullable<PdfSection['metrics']>): Content[] {
  const count = items.length >= 7 ? 4 : 3
  const rows: Content[] = []
  for (let i = 0; i < items.length; i += count) {
    const cells: Content[] = items.slice(i, i + count).map(item => ({
      stack: [
        { text: item.label, color: muted, fontSize: 8.3 },
        { text: item.value, fontSize: 15, bold: true, margin: [0, 2, 0, 0] },
      ],
      fillColor: '#F3F5F3',
    }))
    while (cells.length < count) cells.push({ text: '' })
    rows.push({
      table: { widths: Array(count).fill('*'), body: [cells] },
      layout: {
        hLineWidth: () => 0, vLineWidth: () => 2, vLineColor: () => '#FFFFFF',
        paddingLeft: () => 7, paddingRight: () => 6, paddingTop: () => 6, paddingBottom: () => 6,
      },
      margin: [0, 0, 0, 2],
    })
  }
  return rows
}

function dataTable(table: NonNullable<PdfSection['table']>): Content {
  const weights = table.widths ?? table.headers.map(() => 1)
  const sum = weights.reduce((a, b) => a + b, 0)
  return {
    fontSize: 9.2,
    table: {
      // Percentage widths include the horizontal padding assigned by pdfmake.
      widths: weights.map(weight => (100 * weight / sum) + '%'),
      headerRows: 1, keepWithHeaderRows: 1,
      body: [
        table.headers.map(text => ({ text, color: muted, bold: true, fontSize: 8 })),
        ...table.rows,
      ],
    },
    layout: {
      fillColor: row => row === 0 ? '#EEF1EF' : null,
      hLineWidth: i => i > 1 ? 0.45 : 0, hLineColor: () => '#DFE4E0', vLineWidth: () => 0,
      paddingLeft: () => 5, paddingRight: () => 5, paddingTop: () => 4, paddingBottom: () => 4,
    },
    margin: [0, 3, 0, 0],
  }
}

function barChart(bars: NonNullable<PdfSection['bars']>): Content[] {
  const max = Math.max(...bars.map(bar => bar.value), 1)
  const track = 234
  return bars.map(bar => ({
    margin: [0, 2, 0, 2], columnGap: 10,
    columns: [
      { text: bar.label, width: '*', fontSize: 9 },
      { width: track, margin: [0, 4, 0, 0], canvas: [
        { type: 'rect', x: 0, y: 0, w: track, h: 5, color: '#EEF1EF' },
        { type: 'rect', x: 0, y: 0, w: track * bar.value / max, h: 5, color: bar.color ?? red },
      ] },
      { text: bar.display, width: 72, alignment: 'right', bold: true, fontSize: 9 },
    ],
  }))
}

function sectionContent(section: PdfSection): Content[] {
  const nodes: Content[] = [{ text: section.title, headlineLevel: 2, bold: true, fontSize: 13, margin: [0, 12, 0, 5] }]
  if (section.chapter) nodes.unshift({
    text: section.chapter, pageBreak: 'before', fontSize: 20, bold: true, margin: [0, 2, 0, 0],
  })
  if (section.metrics) nodes.push(...metricGrid(section.metrics))
  if (section.timeline) nodes.push(...drawTimeline(section.timeline, width))
  if (section.bars) nodes.push(...barChart(section.bars))
  for (const line of section.text ?? []) nodes.push({ text: line, margin: [0, 4, 0, 0] })
  if (section.table) nodes.push(dataTable(section.table))
  return nodes
}

export async function downloadReport(report: PdfReport) {
  const formed = new Intl.DateTimeFormat('ru-RU', {
    timeZone: 'Asia/Almaty', dateStyle: 'short', timeStyle: 'short',
  }).format(new Date())
  const definition: TDocumentDefinitions = {
    info: { title: report.title, author: 'ShiftPulse' },
    pageSize: 'A4', pageMargins: [inset, 45, inset, 44],
    defaultStyle: { font: 'Inter', color: ink, fontSize: 10, lineHeight: 1.15 },
    header: {
      margin: [inset, 20, inset, 0], columns: [
        { text: 'ShiftPulse', bold: true, fontSize: 10, color: red },
        { text: 'Производственная отчётность', alignment: 'right', fontSize: 8, color: muted },
      ],
    },
    footer: (page, pages) => ({
      margin: [inset, 12, inset, 0], fontSize: 8, color: muted,
      columns: [{ text: 'Сформировано ' + formed + ' · UTC+05:00' }, { text: page + ' / ' + pages, alignment: 'right' }],
    }),
    content: [
      { text: report.title, fontSize: 22, bold: true, margin: [0, 2, 0, 6] },
      ...report.meta.map(text => ({ text, color: muted })),
      ...report.sections.flatMap(sectionContent),
    ],
    pageBreakBefore: (node, context) => node.headlineLevel === 2 && context.getFollowingNodesOnPage().length === 0,
  }
  await pdfMake.createPdf(definition).download(report.filename)
}
