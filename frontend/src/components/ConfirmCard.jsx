import { rupee } from '../api'

function ResultRow({ r }) {
  if (r.kind === 'credit' || r.kind === 'payment') {
    const credit = r.kind === 'credit'
    return (
      <div className="res-row">
        <div className="res-name">
          {r.customer.name}
          {r.new_customer && <span className="pill new">Naya khata</span>}
          {r.corrected && <span className="pill">Badla: {rupee(r.previous_amount)} → {rupee(r.amount)}</span>}
        </div>
        <div className="res-line">
          <span className={`badge ${credit ? 'red' : 'green'}`}>{credit ? '+' : '−'}{rupee(r.amount)}</span>
          <span className="res-bal">
            <small>{r.customer.balance < 0 ? 'Advance' : 'Kul baaki'}</small>
            {rupee(Math.abs(r.customer.balance))}
          </span>
        </div>
      </div>
    )
  }
  if (r.kind === 'restock' && (r.items.length || r.duplicates.length)) {
    return (
      <div className="res-row">
        <div className="res-sub">Restock list</div>
        <div className="tags">
          {r.items.map((i) => <span key={i} className="tag">+ {i}</span>)}
          {r.duplicates.map((i) => <span key={i} className="tag dim">{i} (pehle se)</span>)}
        </div>
      </div>
    )
  }
  if (r.kind === 'balance' || r.kind === 'reminder') {
    return (
      <div className="res-row">
        <div className="res-name">{r.customer.name}</div>
        <div className="res-line">
          <span className="res-bal"><small>Baaki</small>{rupee(r.customer.balance)}</span>
        </div>
      </div>
    )
  }
  if (r.kind === 'undo_tx') {
    return <div className="res-row"><div className="res-sub">{r.customer.name}: {rupee(r.amount)} {r.type === 'credit' ? 'udhaar' : 'jama'} hataya → baaki {rupee(r.customer.balance)}</div></div>
  }
  if (r.kind === 'undo_restock') {
    return <div className="res-row"><div className="tags">{r.items.map((i) => <span key={i} className="tag dim">− {i}</span>)}</div></div>
  }
  return null
}

export default function ConfirmCard({ resp, onUndo, onChoose, onClose, progressKey }) {
  if (!resp) return null
  const type = resp.card?.type || 'info'
  const tone = { credit: 'amber', payment: 'green', restock: 'blue', balance: 'blue', undo: 'grey', correction: 'amber',
    retry: 'red', error: 'red', ask: 'purple', info: 'grey', summary: 'blue' }[type] || 'grey'
  const showTimer = resp.status !== 'ask'
  return (
    <div className={`card confirm ${tone}`} role="status" aria-live="polite">
      <button className="card-x" onClick={onClose} aria-label="Close">×</button>
      {resp.card?.title && <div className="card-title">{resp.card.title}</div>}
      {resp.results?.map((r, i) => <ResultRow key={i} r={r} />)}
      {type === 'ask' && resp.card?.options?.length > 0 && (
        <div className="choices">
          {resp.card.options.map((o) => (
            <button key={o.id} className="choice" onClick={() => onChoose(o)}>{o.name}</button>
          ))}
        </div>
      )}
      <div className="card-speech">“{resp.speech}”</div>
      {resp.action?.type === 'open_whatsapp' && (
        <a className="btn wa small" href={resp.action.url} target="_blank" rel="noreferrer">💬 WhatsApp kholein</a>
      )}
      {resp.command_id && (
        <button className="undo-btn" onClick={() => onUndo(resp.command_id)}>↶ Undo</button>
      )}
      {showTimer && <div key={progressKey} className="card-timer" />}
    </div>
  )
}
