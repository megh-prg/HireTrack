import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api, type TailorResult } from '../api'
import { PrepList } from '../components/PrepList'
import { ResumePreview } from '../components/ResumePreview'
import { Card, Chip, Field, PageHeader, Score } from '../components/ui'
import { TRACK_LABELS } from '../format'

export default function Tailor() {
  const [form, setForm] = useState({ title: '', company: '', location: '', description: '' })
  const [result, setResult] = useState<TailorResult | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const set = (key: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
    setForm({ ...form, [key]: e.target.value })

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError(null)
    setResult(null)
    try {
      setResult(await api.start.tailor(form))
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusy(false)
    }
  }

  const download = (fmt: 'pdf' | 'docx') =>
    result && api.optimizer.download(result.job.id, fmt).catch((e: Error) => setError(e.message))

  const opt = result?.optimization

  return (
    <>
      <PageHeader
        title="Tailor to a job"
        subtitle="Paste the job description you're applying to. You'll get your fit, an ATS-tailored résumé that never invents experience, and prep for this exact job."
        actions={<Link className="btn" to="/">← Your jobs</Link>}
      />

      <Card>
        <form onSubmit={submit}>
          <div className="grid halves" style={{ gap: 10 }}>
            <Field label="Job title">
              <input value={form.title} onChange={set('title')} placeholder="Python Backend Engineer" />
            </Field>
            <Field label="Company">
              <input value={form.company} onChange={set('company')} placeholder="Acme" />
            </Field>
          </div>
          <div style={{ marginTop: 10 }}>
            <Field label="Location (optional)">
              <input value={form.location} onChange={set('location')} placeholder="Bengaluru / Remote" />
            </Field>
          </div>
          <div style={{ marginTop: 10 }}>
            <Field label="Job description" full>
              <textarea
                required
                minLength={30}
                rows={12}
                style={{ width: '100%' }}
                value={form.description}
                onChange={set('description')}
                placeholder="Paste the full job description here…"
              />
            </Field>
          </div>
          {error && <div className="alert" style={{ marginTop: 12 }}>{error}</div>}
          <div style={{ marginTop: 12, display: 'flex', gap: 12, alignItems: 'center' }}>
            <button className="btn primary" disabled={busy || form.description.trim().length < 30}>
              {busy ? 'Tailoring…' : 'Tailor my résumé & prep'}
            </button>
            {busy && <span className="small muted">Scoring and rewriting your résumé, about 10–30 seconds…</span>}
          </div>
        </form>
      </Card>

      {result && opt && (
        <>
          <div className="grid halves section">
            <Card title="Your fit for this job">
              <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                <Score value={result.match_score} />
                <span className="small muted">match score from your skills, the title and the location</span>
              </div>
              <div className="chips" style={{ marginTop: 10 }}>
                {result.matched_skills.map((s) => <Chip key={s} tone="good">✓ {s}</Chip>)}
                {result.missing_skills.map((s) => <Chip key={s} tone="danger">✗ {s}</Chip>)}
              </div>
            </Card>

            <Card title="ATS score">
              <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
                <span><Score value={opt.score_before} /> <span className="small muted">your résumé now</span></span>
                {opt.score_after !== null && (
                  <span>→ <Score value={opt.score_after} /> <span className="small muted">tailored</span></span>
                )}
              </div>
              {opt.missing_keywords.length > 0 && (
                <>
                  <div className="sub" style={{ marginTop: 10 }}>Keywords this job wants that your résumé lacks</div>
                  <div className="chips" style={{ marginTop: 4 }}>
                    {opt.missing_keywords.map((k) => <Chip key={k} tone="danger">{k}</Chip>)}
                  </div>
                  <p className="small muted">Only add these if you really have the skill. Otherwise, they're what to learn next.</p>
                </>
              )}
            </Card>
          </div>

          <Card
            className="section"
            title="Tailored résumé"
            actions={
              opt.optimized_resume && (
                <div style={{ display: 'flex', gap: 8 }}>
                  <button className="btn small" onClick={() => download('pdf')}>Download PDF</button>
                  <button className="btn small" onClick={() => download('docx')}>Download DOCX</button>
                </div>
              )
            }
          >
            {!opt.ai_available && (
              <p className="muted">
                The AI rewrite didn't run this time (the free AI service may be busy). Try again in a minute. Your ATS score and keyword gaps above are still accurate.
              </p>
            )}
            {opt.unsupported_claims.length > 0 && (
              <div className="alert">
                <strong>Kept honest:</strong> these suggestions were removed because your résumé doesn't support them:
                <ul>{opt.unsupported_claims.map((c, i) => <li key={i}>{c}</li>)}</ul>
              </div>
            )}
            {opt.optimized_resume && <ResumePreview resume={opt.optimized_resume} />}
          </Card>

          <Card className="section" title="Prep for this job">
            <p className="small muted" style={{ marginTop: -6 }}>
              Focus areas: {result.prep_tracks.map((t) => TRACK_LABELS[t] ?? t).join(', ')}. Questions about the
              skills you're missing come first.
            </p>
            <PrepList questions={result.prep} />
          </Card>
        </>
      )}
    </>
  )
}
