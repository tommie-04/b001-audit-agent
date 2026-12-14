import { useEffect, useRef } from 'react'
import { watchRun } from './client'

// Subscribing (including reloads and reconnects) never creates a run.
export function RunMonitor({ id, token, archived, onChange }) {
  const handler = useRef(onChange)
  handler.current = onChange
  useEffect(() => {
    const controller = new AbortController()
    const signal = controller.signal
    function patch(value, event) {
      if (!signal.aborted) handler.current(value, event)
    }
    watchRun({
      archived,
      id,
      token,
      signal,
      onEvent: (event) => patch({}, event),
      onConnection: (connection) => patch({ connection }),
      onState: (state) => patch(state),
    }).catch((err) => patch({ issue: err.message }))
    return () => controller.abort()
  }, [id, token, archived])
  return null
}

export function applyUpdate(data, version, patch, event) {
  const run = data.runs[version]
  const log = data.events[version] || []
  if (event && log.some((row) => row.id === event.id)) return data
  const stage = {
    attempt_started: 'collecting',
    evidence_ready: 'evidence_ready',
  }[event?.event]
  if (stage && !['completed', 'error'].includes(run.state))
    patch = { ...patch, state: stage }
  return {
    ...data,
    runs: { ...data.runs, [version]: { ...run, ...patch } },
    events: event
      ? { ...data.events, [version]: [...log, event] }
      : data.events,
  }
}
