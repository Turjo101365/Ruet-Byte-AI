// Replays a night file against the backend, the same way tests/replay.py does.
export const GRADED = ['decision', 'reason_codes', 'matched_rules', 'actions', 'balance_after', 'facts']

const same = (a, b) => JSON.stringify(a) === JSON.stringify(b)

export function diff(exp, got) {
  const out = []
  if (got.status !== exp.status) out.push(`status ${got.status} ≠ ${exp.status}`)
  const b = got.body || {}
  if ('error' in exp.body) {
    if (b.error !== exp.body.error) out.push(`error ${b.error} ≠ ${exp.body.error}`)
    return out
  }
  for (const k of GRADED) {
    if (!(k in exp.body)) continue
    if (k === 'facts') {
      for (const [fk, fv] of Object.entries(exp.body.facts)) {
        if (!same((b.facts || {})[fk], fv)) out.push(`facts.${fk}`)
      }
    } else if (!same(b[k], exp.body[k])) out.push(k)
  }
  return out
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

// Groups deliveries into steps: a single in-order delivery, or a whole out-of-order wave.
export function plan(night) {
  const d = night.deliveries
  const steps = []
  let wave = 0
  for (let i = 0; i < d.length;) {
    if (d[i].wave === 'ooo') {
      const block = d[i].block ?? 0
      let idx = []
      while (i < d.length && d[i].wave === 'ooo' && (d[i].block ?? 0) === block) idx.push(i++)
      const order = night.waves?.[wave++]?.order
      if (order) {
        const bySeq = Object.fromEntries(idx.map((j) => [d[j].event.seq, j]))
        idx = [...order.filter((s) => s in bySeq).map((s) => bySeq[s]), ...idx.filter((j) => !order.includes(d[j].event.seq))]
      }
      steps.push(idx)
    } else steps.push([i++])
  }
  return steps
}

export async function runNight(night, sid, send, onResult) {
  const d = night.deliveries
  const home = d.find((x) => x.event?.type === 'SESSION_START')?.event.session_id
  for (const step of plan(night)) {
    const tasks = []
    // A late copy waits before it is sent, so it lands after the gap timeout like in the real night.
    if (d[step[0]].delay_ms) await sleep(d[step[0]].delay_ms)
    for (const j of step) {
      const raw = d[j].event
      // Map the night's own session to the fresh id; a deliberately foreign id (UNKNOWN_SESSION test) stays foreign.
      const ev = raw && typeof raw === 'object' && !Array.isArray(raw) && raw.session_id === home ? { ...raw, session_id: sid } : raw
      tasks.push(send(ev).then((got) => onResult(j, got, step.length > 1)))
      if (step.length > 1) await sleep(50)
    }
    await Promise.all(tasks)
  }
}
