import { useState } from 'react'
import { api } from '../api'

export default function RestockTab({ items, summary, onChanged, toast }) {
  const [busy, setBusy] = useState(false)
  const pending = items.filter((i) => !i.ordered)
  const ordered = items.filter((i) => i.ordered).slice(0, 15)

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(summary?.distributor_order_text || pending.map((i, n) => `${n + 1}. ${i.item_name}`).join('\n'))
      toast('Order copy ho gaya')
    } catch {
      toast('Copy nahi hua')
    }
  }
  const mark = async (ids) => {
    setBusy(true)
    try { await api.markOrdered(ids); onChanged() } finally { setBusy(false) }
  }

  return (
    <div className="list">
      {pending.length === 0 && <div className="empty">Restock list khaali hai. Boliye: “Maggi khatam ho gayi”.</div>}
      {pending.map((i) => (
        <div key={i.id} className="row restock">
          <span className="dot" />
          <span className="row-name grow">{i.item_name}</span>
          <button className="btn small ghost" disabled={busy} onClick={() => mark([i.id])}>✓ Ordered</button>
        </div>
      ))}
      {pending.length > 0 && (
        <div className="restock-actions">
          <button className="btn" onClick={copy}>📋 Copy Restock Order</button>
          {summary?.distributor_whatsapp_url && (
            <a className="btn wa" href={summary.distributor_whatsapp_url} target="_blank" rel="noreferrer">WhatsApp Distributor</a>
          )}
          <button className="btn ghost" disabled={busy} onClick={() => mark(null)}>Sab ordered mark karein</button>
        </div>
      )}
      {ordered.length > 0 && (
        <>
          <div className="section-label">Order ho chuka</div>
          {ordered.map((i) => (
            <div key={i.id} className="row restock done">
              <span className="dot done" />
              <span className="row-name grow">{i.item_name}</span>
            </div>
          ))}
        </>
      )}
    </div>
  )
}
