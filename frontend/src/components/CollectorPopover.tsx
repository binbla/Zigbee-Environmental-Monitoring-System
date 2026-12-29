import { useCallback, useEffect, useId, useRef, useState, type ReactNode } from 'react'
import { ChevronDown } from 'lucide-react'

const edge = 8
const gap = 5
const maximumWidth = 390

export default function CollectorPopover({label, children}: {label: string; children: ReactNode}) {
  const id = useId()
  const trigger = useRef<HTMLButtonElement>(null)
  const popover = useRef<HTMLDivElement>(null)
  const [open, setOpen] = useState(false)

  const place = useCallback(() => {
    if (!trigger.current || !popover.current) return
    const anchor = trigger.current.getBoundingClientRect()
    const viewport = window.visualViewport
    const top = viewport?.offsetTop ?? 0
    const left = viewport?.offsetLeft ?? 0
    const bottom = top + (viewport?.height ?? document.documentElement.clientHeight)
    const right = left + (viewport?.width ?? document.documentElement.clientWidth)
    const above = anchor.top - top - gap - edge
    const below = bottom - anchor.bottom - gap - edge
    const openUp = above > below
    const width = Math.min(maximumWidth, right - left - 2 * edge)
    const style = popover.current.style
    style.width = width + 'px'
    style.left = Math.max(left + edge, Math.min(anchor.left, right - edge - width)) + 'px'
    style.top = openUp ? 'auto' : anchor.bottom + gap + 'px'
    style.bottom = openUp ? window.innerHeight - anchor.top + gap + 'px' : 'auto'
    style.maxHeight = Math.max(0, openUp ? above : below) + 'px'
  }, [])

  useEffect(() => {
    if (!open) return
    const viewport = window.visualViewport
    window.addEventListener('scroll', place, {capture: true, passive: true})
    window.addEventListener('resize', place)
    viewport?.addEventListener('resize', place)
    viewport?.addEventListener('scroll', place)
    return () => {
      window.removeEventListener('scroll', place, true)
      window.removeEventListener('resize', place)
      viewport?.removeEventListener('resize', place)
      viewport?.removeEventListener('scroll', place)
    }
  }, [open, place])

  return <>
    <button ref={trigger} className="trend-picker-trigger" type="button" popoverTarget={id}>
      {label}<ChevronDown size={14} aria-hidden="true"/>
    </button>
    <div id={id} ref={popover} className="trend-picker-body" popover="auto"
      onBeforeToggle={event => {
        const opening = event.newState === 'open'
        if (opening) place()
        setOpen(opening)
      }}>
      {children}
    </div>
  </>
}
