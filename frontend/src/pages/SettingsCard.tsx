import type { ReactNode } from 'react'

export default function SettingsCard({title, icon, status, id, headingId, children}: {
  title: string; icon?: ReactNode; status?: ReactNode; id?: string; headingId?: string; children: ReactNode
}) {
  return <section className="panel" id={id} aria-labelledby={headingId}>
    <h2 id={headingId}>{icon}{title}{status != null && <span>{status}</span>}</h2>
    {children}
  </section>
}
