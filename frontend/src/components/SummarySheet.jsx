import { useState } from 'react'
import { rupee } from '../api'

export default function SummarySheet({ summary, onClose, toast }) {
  const [showDues, setShowDues] = useState(false)
  if (!summary) return null

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(summary.distributor_order_text)
      toast('Order copy ho gaya')
    } catch {
      toast('Copy nahi hua')
    }
  }

  return (
    <div className="sheet-backdrop" onClick={onClose}>
      <div className="sheet" onClick={(e) => e.stopPropagation()} role="dialog" aria-label="Aaj ka hisaab">
        <div className="sheet-handle" />
        <div className="sheet-head">
          <h2>Aaj ka Hisaab</h2>
          <button className="card-x" onClick={onClose} aria-label="Close">×</button>
        </div>
        <div className="stats">
          <div className="stat red"><small>Udhaar diya</small><b>{rupee(summary.credit_total)}</b><span>{summary.credit_count} entries</span></div>
          <div className="stat green"><small>Jama hua</small><b>{rupee(summary.payment_total)}</b><span>{summary.payment_count} entries</span></div>
          <div className="stat"><small>Bazaar mein baaki</small><b>{rupee(summary.outstanding_total)}</b><span>{summary.reminders.length} log</span></div>
          <div className="stat blue"><small>Restock</small><b>{summary.restock_count}</b><span>items</span></div>
        </div>

        {summary.restock_count > 0 && (
          <div className="tags sheet-tags">
            {summary.restock.map((r) => <span key={r.id} className="tag">{r.item_name}</span>)}
          </div>
        )}

        <div className="sheet-actions">
          <button className="btn wa big" onClick={() => setShowDues((s) => !s)} disabled={!summary.reminders.length}>
            💬 Send WhatsApp Reminder
          </button>
          {showDues && (
            <div className="dues">
              {summary.reminders.map((c) => (
                <a key={c.id} className="due" href={c.whatsapp_url} target="_blank" rel="noreferrer">
                  <span>{c.name}{!c.has_phone && <small> (number nahi)</small>}</span>
                  <b>{rupee(c.balance)}</b>
                </a>
              ))}
            </div>
          )}
          <button className="btn big" onClick={copy} disabled={!summary.restock_count}>📋 Copy Restock Order</button>
          {summary.distributor_whatsapp_url && (
            <a className="btn ghost big" href={summary.distributor_whatsapp_url} target="_blank" rel="noreferrer">Distributor ko WhatsApp</a>
          )}
        </div>
        <p className="hint">Boliye “haan bhejo” — distributor ko order WhatsApp pe khul jayega.</p>
      </div>
    </div>
  )
}
