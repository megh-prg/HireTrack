import type { OptimizedResume } from '../api'
import { Chip } from './ui'

export function ResumePreview({ resume }: { resume: OptimizedResume }) {
  return (
    <div className="optimized">
      {resume.summary && (
        <>
          <h4>Summary</h4>
          <p className="muted">{resume.summary}</p>
        </>
      )}
      {resume.skills && resume.skills.length > 0 && (
        <>
          <h4>Skills</h4>
          <div className="chips">
            {resume.skills.map((s) => (
              <Chip key={s} tone="good">{s}</Chip>
            ))}
          </div>
        </>
      )}
      {resume.experience && resume.experience.length > 0 && (
        <>
          <h4>Experience</h4>
          <ul>{resume.experience.map((e, i) => <li key={i}>{e}</li>)}</ul>
        </>
      )}
      {resume.projects && resume.projects.length > 0 && (
        <>
          <h4>Projects</h4>
          <ul>{resume.projects.map((p, i) => <li key={i}>{p}</li>)}</ul>
        </>
      )}
    </div>
  )
}
