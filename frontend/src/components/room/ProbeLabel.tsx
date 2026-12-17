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
      {display.readings && reading && <span className="scene-label-values">
        {have ? reading?.metrics.map(metric => <span key={metric.id} title={metric.label}
          className={state.has(metric.measurement_type) ? 'reading-temp' : 'reading-stale'}>
          {number(metric.value, metric.decimals)} {metric.unit}
        </span>) : '等待上报'}
      </span>}
    </span>
  </>
  const dotOnly = !display.names && !(reading && display.readings)
  const className = 'scene-label' + (!state.size ? ' scene-label-stale' : '') + (dotOnly ? ' dot-only' : '')
  const label = dotOnly ? reading?.name || probe.name : undefined
  return reading
    ? <a className={className} aria-label={label} href={'/channels/' + reading.channelId}>{body}</a>
    : <span className={className} title={label}>{body}</span>
}
