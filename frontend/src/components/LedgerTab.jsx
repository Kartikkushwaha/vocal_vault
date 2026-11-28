import { useState } from 'react'
import { api, rupee } from '../api'

function timeAgo(iso) {
  const d = new Date(iso)
  const diff = (Date.now() - d.getTime()) / 1000
  if (diff < 60) return 'abhi'
  if (diff < 3600) return `${Math.floor(diff / 60)} min pehle`
  if (diff < 86400) return `${Math.floor(diff / 3600)} ghante pehle`
  return d.toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })
}

function reminderUrl(c, shop = 'hamari dukaan') {
  const text = `Namaste ${c.name}, ${shop} mein aapka ${rupee(c.balance)} baaki hai. Kripya suvidha anusaar jama kar dijiye. Dhanyavaad!`
  const digits = (c.phone || '').replace(/\D/g, '')
  const num = digits.length === 10 ? '91' + digits : digits
  return `https://wa.me/${num}?text=${encodeURIComponent(text)}`
}

export default function LedgerTab({ customers, transactions, onChanged, highlightId, reminderLinks = {} }) {
  const [open, setOpen] = useState(null)
  const [q, setQ] = useState('')
  const [phoneEdit, setPhoneEdit] = useState('')

  const list = customers.filter((c) => c.name.toLowerCase().includes(q.toLowerCase()))
  if (!customers.length) return <div className="empty">Abhi koi khata nahi. Mic dabake boliye: “Sharma ji ke 100 udhaar likh do”.</div>

  return (
    <div className="list">
      <input className="search" placeholder="Naam dhoondhein…" value={q} onChange={(e) => setQ(e.target.value)} />
      {list.map((c) => {
        const txs = transactions.filter((t) => t.customer_id === c.id).slice(0, 6)
        const isOpen = open === c.id
        return (
          <div key={c.id} className={`row ${highlightId === c.id ? 'flash' : ''}`}>
            <button className="row-main" onClick={() => { setOpen(isOpen ? null : c.id); setPhoneEdit(c.phone || '') }}>
              <span className="avatar">{c.name.trim()[0]?.toUpperCase()}</span>
              <span className="row-text">
                <span className="row-name">{c.name}</span>
                <span className="row-sub">{timeAgo(c.updated_at)}{c.phone ? ' · 📱' : ''}</span>
              </span>
              <span className={`amount ${c.balance > 0 ? 'due' : c.balance < 0 ? 'adv' : 'zero'}`}>
                {c.balance < 0 ? `${rupee(-c.balance)} adv` : rupee(c.balance)}
              </span>
            </button>
            {isOpen && (
              <div className="row-detail">
                {txs.length ? txs.map((t) => (
                  <div key={t.id} className="tx">
                    <span className={t.type === 'credit' ? 'red' : 'green'}>{t.type === 'credit' ? '+' : '−'}{rupee(t.amount)}</span>
                    <span className="tx-text" title={t.raw_transcript}>{t.type === 'credit' ? 'Udhaar' : 'Jama'} · {timeAgo(t.created_at)}</span>
                  </div>
                )) : <div className="row-sub">Koi entry nahi</div>}
                <div className="detail-actions">
                  <input
                    className="phone"
                    inputMode="tel"
                    placeholder="WhatsApp number"
                    value={phoneEdit}
                    onChange={(e) => setPhoneEdit(e.target.value)}
                  />
                  <button className="btn small" onClick={async () => { await api.setPhone(c.id, phoneEdit); onChanged() }}>Save</button>
                  {c.balance > 0 && (
                    <a className="btn small wa" href={reminderLinks[c.id] || reminderUrl(c)} target="_blank" rel="noreferrer">WhatsApp Reminder</a>
                  )}
                </div>
              </div>
            )}
          </div>
        )
      })}
    </div>
  )
}
