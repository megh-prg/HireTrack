import type { PrepQuestion } from '../api'
import { TRACK_LABELS } from '../format'
import Markdown from './Markdown'
import { Chip, Empty } from './ui'

/** Expandable interview questions with model answers. */
export function PrepList({ questions }: { questions: PrepQuestion[] }) {
  if (questions.length === 0) return <Empty>No questions yet.</Empty>
  return (
    <>
      {questions.map((q) => (
        <details key={q.id} className="list-item" style={{ display: 'block' }}>
          <summary style={{ cursor: 'pointer', display: 'flex', gap: 12, alignItems: 'center' }}>
            <Chip tone="accent">{TRACK_LABELS[q.track] ?? q.track}</Chip>
            <span className="grow" style={{ fontWeight: 600 }}>{q.question}</span>
          </summary>
          {q.answer ? <Markdown text={q.answer} /> : <p className="muted">No model answer yet.</p>}
        </details>
      ))}
    </>
  )
}
