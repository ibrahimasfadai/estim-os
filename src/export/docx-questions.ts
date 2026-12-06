/**
 * "Frågor till beställaren" as Word (docx, lazy-loaded): numbered questions with source refs and impact in hours.
 */
import { AlignmentType, BorderStyle, Document, Footer, Packer, PageNumber, Paragraph, TextRun } from 'docx'
import type { AnbudDocModel } from './model'

const INK = '17162B', MUTED = '5F5E6B'
const FONT = 'Calibri'

const p = (text: string, o: { size?: number; bold?: boolean; color?: string; after?: number; before?: number; indent?: number } = {}) =>
  new Paragraph({
    spacing: { after: o.after ?? 80, before: o.before ?? 0 },
    indent: o.indent ? { left: o.indent } : undefined,
    children: [new TextRun({ text, size: o.size ?? 22, bold: o.bold, color: o.color ?? INK, font: FONT })],
  })

const labelled = (label: string, value: string) =>
  new Paragraph({
    spacing: { after: 40 },
    indent: { left: 400 },
    children: [
      new TextRun({ text: `${label}: `, size: 19, color: MUTED, font: FONT }),
      new TextRun({ text: value, size: 19, color: INK, font: FONT }),
    ],
  })

export async function buildQuestionsDocx(m: AnbudDocModel): Promise<Blob> {
  const pr = m.project
  const head: Paragraph[] = [
    p('Frågor till beställaren', { size: 36, bold: true, after: 60 }),
    p(pr.name, { size: 24, color: MUTED, after: 240 }),
    labelled('Till', m.recipient),
    labelled('Entreprenad', pr.contract),
    ...(pr.questionsDeadline ? [labelled('Sista dag för frågor', pr.questionsDeadline)] : []),
    labelled('Datum', m.date),
    labelled('Antal frågor', String(m.questions.length)),
    new Paragraph({ spacing: { after: 200 }, border: { bottom: { style: BorderStyle.SINGLE, size: 4, color: 'E4E3DF', space: 8 } }, children: [] }),
  ]
  const body: Paragraph[] = m.questions.flatMap((q) => [
    new Paragraph({
      spacing: { before: 220, after: 60 },
      keepNext: true,
      children: [
        new TextRun({ text: `Fråga ${q.n}. `, bold: true, size: 23, color: INK, font: FONT }),
        new TextRun({ text: q.text, bold: true, size: 23, color: INK, font: FONT }),
      ],
    }),
    new Paragraph({ spacing: { after: 60 }, indent: { left: 400 }, keepNext: true, children: [new TextRun({ text: q.why, size: 21, color: INK, font: FONT })] }),
    labelled('Påverkan', q.impact),
    ...(q.posts.length ? [labelled('Poster i kalkylen', q.posts.join(', '))] : []),
    ...(q.src ? [labelled('Källa', q.src)] : []),
  ])
  const sender: Paragraph[] = [
    p('Svar önskas skriftligt.', { before: 360, color: MUTED, size: 20 }),
  ]

  const doc = new Document({
    creator: '',
    title: `Frågor till beställaren – ${pr.name}`,
    styles: { default: { document: { run: { font: FONT, size: 22, color: INK } } } },
    sections: [{
      properties: { page: { margin: { top: 1300, bottom: 1300, left: 1400, right: 1400 } } },
      footers: {
        default: new Footer({
          children: [new Paragraph({
            alignment: AlignmentType.RIGHT,
            children: [
              new TextRun({ text: `Frågor till beställaren – ${pr.name} · Sida `, size: 16, color: MUTED, font: FONT }),
              new TextRun({ children: [PageNumber.CURRENT], size: 16, color: MUTED, font: FONT }),
              new TextRun({ text: ' av ', size: 16, color: MUTED, font: FONT }),
              new TextRun({ children: [PageNumber.TOTAL_PAGES], size: 16, color: MUTED, font: FONT }),
            ],
          })],
        }),
      },
      children: [...head, ...body, ...sender],
    }],
  })
  return Packer.toBlob(doc)
}
