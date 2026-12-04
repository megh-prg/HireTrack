import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api, type DiscoverResult } from '../api'
import { PrepList } from '../components/PrepList'
import { Card, Chip, Empty, Field, PageHeader, Score, Status } from '../components/ui'
import { formatLocation, TRACK_LABELS } from '../format'
import { useApi } from '../hooks'

type Step = 'idle' | 'reading' | 'profile' | 'jobs'

const STEP_TEXT: Record<Step, string> = {
  idle: '',
  reading: 'Reading your résumé…',
  profile: 'Finding your skills and target roles…',
  jobs: 'Searching live openings for you (takes up to a minute)…',
}

function Upload({ onDone }: { onDone: (r: DiscoverResult) => void }) {
  const [file, setFile] = useState<File | null>(null)
  const [text, setText] = useState('')
  const [paste, setPaste] = useState(false)
  const [location, setLocation] = useState('')
  const [step, setStep] = useState<Step>('idle')
  const [error, setError] = useState<string | null>(null)

  const ready = paste ? text.trim().length > 50 : !!file

  const go = async () => {
    setError(null)
    try {
      setStep('reading')
      if (paste) await api.resume.save(text)
      else if (file) await api.resume.upload(file)
      setStep('profile')
      await api.resume.buildProfile()
      setStep('jobs')
      onDone(await api.start.discover(location.trim()))
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setStep('idle')
    }
  }

  const busy = step !== 'idle'

  return (
    <div style={{ maxWidth: 620, margin: '6vh auto 0' }}>
      <PageHeader
        title="Upload your résumé"
        subtitle="We read your skills, find live jobs that fit you, and build an interview-prep plan for your gaps. No sign-up."
      />
      <Card>
        {!paste ? (
          <label
            className="card"
            style={{ display: 'block', textAlign: 'center', padding: '34px 16px', cursor: 'pointer', borderStyle: 'dashed' }}
          >
            <div style={{ fontSize: 28 }} aria-hidden>📄</div>
            <div style={{ fontWeight: 600, marginTop: 6 }}>{file ? file.name : 'Choose your résumé (PDF or DOCX)'}</div>
            <div className="small muted">{file ? 'Click to choose a different file' : 'Up to 5 MB'}</div>
            <input type="file" accept=".pdf,.docx" hidden onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          </label>
        ) : (
          <textarea
            rows={10}
            style={{ width: '100%' }}
            placeholder="Paste your résumé text here…"
            value={text}
            onChange={(e) => setText(e.target.value)}
          />
        )}
        <button className="btn ghost small" style={{ marginTop: 6 }} onClick={() => setPaste(!paste)} disabled={busy}>
          {paste ? 'Upload a file instead' : 'Or paste the text instead'}
        </button>

        <div style={{ marginTop: 12 }}>
          <Field label="Where do you want to work? (optional)">
            <input value={location} onChange={(e) => setLocation(e.target.value)} placeholder="e.g. Bengaluru" />
          </Field>
        </div>

        {error && <div className="alert" style={{ marginTop: 12 }}>{error}</div>}

        <div style={{ marginTop: 14, display: 'flex', gap: 12, alignItems: 'center', flexWrap: 'wrap' }}>
          <button className="btn primary" disabled={!ready || busy} onClick={go}>
            {busy ? 'Working…' : 'Show my jobs & prep plan'}
          </button>
          {busy && <span className="small muted">{STEP_TEXT[step]}</span>}
        </div>
      </Card>
      <p className="small muted" style={{ textAlign: 'center', marginTop: 12 }}>
        Your résumé stays private to this browser session.
      </p>
    </div>
  )
}

function Results({ discovered, onRestart }: { discovered: DiscoverResult | null; onRestart: () => void }) {
  const { data, error, loading, reload } = useApi(
    () =>
      Promise.all([
        api.profile.get(),
        api.matching.top(0, true),
        api.matching.gaps(),
        api.prep.recommended(8),
      ]),
    [],
  )
  const [searching, setSearching] = useState(false)
  const [found, setFound] = useState<DiscoverResult | null>(discovered)
  const [searchError, setSearchError] = useState<string | null>(null)

  const searchAgain = async () => {
    setSearching(true)
    setSearchError(null)
    try {
      setFound(await api.start.discover(data?.[0].locations[0] ?? ''))
      await reload()
    } catch (e) {
      setSearchError(e instanceof Error ? e.message : String(e))
    } finally {
      setSearching(false)
    }
  }

  if (!data) return <Status loading={loading} error={error} />
  const [profile, jobs, gaps, prep] = data
  const top = jobs.slice(0, 12)
  const failed = found?.sources.filter((s) => s.error) ?? []

  return (
    <>
      <PageHeader
        title="Your jobs & prep plan"
        subtitle="Based on your résumé. Applying to a specific job? Paste its description to tailor your résumé for it."
        actions={
          <>
            <Link className="btn primary" to="/tailor">Paste a job description</Link>
            <button className="btn" onClick={onRestart}>Upload a different résumé</button>
          </>
        }
      />

      <Card title="What we found in your résumé">
        {profile.target_roles.length > 0 && (
          <div className="sub" style={{ marginBottom: 6 }}>
            Roles: <strong>{profile.target_roles.join(', ')}</strong>
          </div>
        )}
        <div className="chips">
          {profile.skills.map((s) => <Chip key={s} tone="good">{s}</Chip>)}
        </div>
        <p className="small muted" style={{ marginBottom: 0 }}>
          Something missing or wrong? <Link to="/settings">Edit your skills</Link> and every score updates.
        </p>
      </Card>

      <div className="grid two section">
        <Card
          title="Best matching jobs"
          actions={
            <button className="btn small" onClick={searchAgain} disabled={searching}>
              {searching ? 'Searching…' : 'Search again'}
            </button>
          }
        >
          {found && (
            <p className="small muted" style={{ marginTop: -6 }}>
              Found {found.found} openings · {found.matched} are a strong match (score 50+).
              {failed.length > 0 && ` ${failed.length} source${failed.length === 1 ? '' : 's'} couldn't be reached.`}
            </p>
          )}
          {searchError && <div className="alert">{searchError}</div>}
          {top.length === 0 && (
            <Empty>
              No openings found yet. Try <strong>Search again</strong>, or add company careers pages in{' '}
              <Link to="/sources">Job sources</Link>.
            </Empty>
          )}
          {top.map((job) => (
            <div className="list-item" key={job.id}>
              <Score value={job.match_score} />
              <div className="grow">
                <div className="title">
                  {job.url ? <a href={job.url} target="_blank" rel="noreferrer">{job.title}</a> : job.title}
                </div>
                <div className="sub">{job.company} · {formatLocation(job)}</div>
                <div className="chips" style={{ marginTop: 4 }}>
                  {job.matched_skills.slice(0, 5).map((s) => <Chip key={s} tone="good">{s}</Chip>)}
                  {job.missing_skills.slice(0, 4).map((s) => <Chip key={s} tone="danger">{s}</Chip>)}
                </div>
              </div>
              <Link className="btn small" to={`/optimizer?job=${job.id}`}>Tailor résumé</Link>
            </div>
          ))}
          {jobs.length > top.length && (
            <div style={{ marginTop: 10 }}>
              <Link className="btn small" to="/matching">See all matching jobs →</Link>
            </div>
          )}
        </Card>

        <Card title="Skills to work on">
          <p className="small muted" style={{ marginTop: -6 }}>Missing most often from jobs that otherwise fit you.</p>
          {gaps.length === 0 && <Empty>No gaps found yet.</Empty>}
          {gaps.map((g) => (
            <div className="list-item" key={g.skill}>
              <div className="grow">
                <div className="title">{g.skill}</div>
                <div className="sub">missing in {g.jobs} job{g.jobs === 1 ? '' : 's'}</div>
              </div>
              {g.track && (
                <Link className="btn small" to={g.track === 'dsa' ? '/dsa' : `/prep?track=${g.track}`}>
                  Study {TRACK_LABELS[g.track]}
                </Link>
              )}
            </div>
          ))}
        </Card>
      </div>

      <Card
        className="section"
        title="Your interview prep plan"
        actions={<Link className="btn small" to="/prep">All questions →</Link>}
      >
        <p className="small muted" style={{ marginTop: -6 }}>
          Picked for the skills your matching jobs ask for. Click a question to see a model answer.
        </p>
        <PrepList questions={prep} />
      </Card>
    </>
  )
}

export default function Start() {
  const { data: resume, loading, error, setData } = useApi(() => api.resume.get(), [])
  const [discovered, setDiscovered] = useState<DiscoverResult | null>(null)

  if (!resume) return <Status loading={loading} error={error} />
  if (!resume.resume_text.trim()) {
    return (
      <Upload
        onDone={(r) => {
          setDiscovered(r)
          setData({ ...resume, resume_text: 'uploaded' })
        }}
      />
    )
  }
  return (
    <Results
      discovered={discovered}
      onRestart={() => {
        setDiscovered(null)
        setData({ ...resume, resume_text: '' })
      }}
    />
  )
}
