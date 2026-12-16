import { ArrowUpRight } from 'lucide-react'
import { number } from '../../format'
import { freshReadings, type Display, type Probe, type Reading } from './model'

export function ProbeLabel({probe, reading, display, now}: {
  probe: Probe; reading?: Reading; display: Display; now: string
}) {
  const state = freshReadings(reading, now)
  const have = reading?.metrics.some(metric => metric.value != null)
  const body = <>
    <span className="scene-label-pin" aria-hidden="true"/>
    <span className="scene-label-body">
      {display.names && <span className="scene-label-name">{reading?.name || probe.name}{reading && <ArrowUpRight size={10}/>}</span>}
      {display.readings && <span className="scene-label-values">
        {have ? reading?.metrics.map(metric => <span key={metric.id} title={metric.label}
          className={state.has(metric.measurement_type) ? 'reading-temp' : 'reading-stale'}>
          {number(metric.value, metric.decimals)} {metric.unit}
        </span>) : reading ? '等待上报' : '未绑定'}
      </span>}
    </span>
  </>
  if (!display.names && !display.readings) return reading
    ? <a className="scene-label dot-only" aria-label={reading?.name || probe.name} href={'/channels/' + reading.channelId}>{body}</a>
    : <span className="scene-label dot-only">{body}</span>
  const className = 'scene-label' + (!state.size ? ' scene-label-stale' : '')
  return reading
    ? <a className={className} href={'/channels/' + reading.channelId}>{body}</a>
    : <span className={className}>{body}</span>
}
