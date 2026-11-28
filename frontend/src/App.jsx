import { useCallback, useEffect, useRef, useState } from 'react'
import { api, rupee } from './api'
import { CARD_MS, WAKE_RE } from './config'
import { activeMode, listen } from './voice/stt'
import { beep, speak, stopSpeaking, unlockTTS } from './voice/tts'
import MicButton from './components/MicButton'
import ConfirmCard from './components/ConfirmCard'
import LedgerTab from './components/LedgerTab'
import RestockTab from './components/RestockTab'
import SummarySheet from './components/SummarySheet'

const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

export default function App() {
  const [ledger, setLedger] = useState({ customers: [], transactions: [], restock: [] })
  const [summary, setSummary] = useState(null)
  const [tab, setTab] = useState('ledger')
  const [micState, setMicState] = useState('idle')
  const [transcript, setTranscript] = useState('')
  const [analyser, setAnalyser] = useState(null)
  const [resp, setResp] = useState(null)
  const [cardKey, setCardKey] = useState(0)
  const [sheetOpen, setSheetOpen] = useState(false)
  const [handsFree, setHandsFree] = useState(false)
  const [typing, setTyping] = useState(false)
  const [typed, setTyped] = useState('')
  const [toastMsg, setToastMsg] = useState('')
  const [backendErr, setBackendErr] = useState('')
  const [health, setHealth] = useState(null)
  const [highlight, setHighlight] = useState(null)

  const pendingRef = useRef(null)
  const handsFreeRef = useRef(false)
  const listenerRef = useRef(null)
  const busyRef = useRef(false)
  const bargeInRef = useRef(false)
  const stateRef = useRef('idle')
  const cardTimer = useRef(null)
  const unlocked = useRef(false)

  const setMic = (s) => {
    stateRef.current = s
    setMicState(s)
  }

  const toast = (m) => {
    setToastMsg(m)
    setTimeout(() => setToastMsg(''), 2200)
  }

  const refresh = useCallback(async () => {
    try {
      const [l, s] = await Promise.all([api.ledger(), api.summary()])
      setLedger(l)
      setSummary(s)
      setBackendErr('')
    } catch (e) {
      setBackendErr(e.message || 'Backend se connect nahi ho paaya')
    }
  }, [])

  useEffect(() => {
    refresh()
    api.health().then(setHealth).catch(() => {})
  }, [refresh])

  const showCard = (r) => {
    clearTimeout(cardTimer.current)
    setResp(r)
    setCardKey((k) => k + 1)
    if (r.status !== 'ask') cardTimer.current = setTimeout(() => setResp(null), CARD_MS)
  }

  // ---------------------------------------------------------------- core --
  const handleAction = (r) => {
    const a = r.action
    if (!a) return
    if (a.type === 'open_whatsapp' && a.url) {
      const w = window.open(a.url, '_blank')
      if (!w) toast('Card pe “WhatsApp kholein” dabaiye')
    }
    if (a.type === 'show_summary') {
      const s = r.results?.find((x) => x.kind === 'summary')?.summary
      if (s) setSummary(s)
      setSheetOpen(true)
    }
  }

  const runCommand = async (text, confidence) => {
    setMic('processing')
    setTranscript(text)
    let r
    try {
      r = await api.voiceCommand(text, confidence ?? null, pendingRef.current)
    } catch (e) {
      r = { status: 'error', speech: 'Server se connect nahi ho paaya.', card: { type: 'error', title: e.message }, results: [] }
    }
    pendingRef.current = r.pending || null
    handleAction(r)
    showCard(r)
    const money = r.results?.find((x) => x.kind === 'credit' || x.kind === 'payment' || x.kind === 'balance')
    if (money) {
      setTab('ledger')
      setHighlight(money.customer.id)
      setTimeout(() => setHighlight(null), 2500)
    } else if (r.results?.some((x) => x.kind === 'restock' && x.items?.length)) setTab('restock')
    refresh()
    setMic('speaking')
    beep(r.status === 'ok' ? 'ok' : 'err')
    await speak(r.speech)
    return r
  }

  const listenOnce = async (timeoutMs) => {
    beep('start')
    setMic('listening')
    setTranscript('')
    const l = listen({ timeoutMs, onInterim: setTranscript, onAnalyser: setAnalyser })
    listenerRef.current = l
    try {
      return await l.result
    } finally {
      listenerRef.current = null
      setAnalyser(null)
    }
  }

  /** One voice conversation: listen -> command -> speak -> (follow-up / hands-free) ... */
  const cycle = async ({ text: initialText, timeoutMs, wake = false } = {}) => {
    if (busyRef.current) return
    busyRef.current = true
    try {
      let next = { text: initialText, timeoutMs, wake }
      while (next) {
        const opts = next
        next = null
        let text = opts.text
        let confidence = null
        if (!text) {
          let res
          try {
            res = await listenOnce(opts.timeoutMs || (opts.wake ? 15000 : 10000))
          } catch (e) {
            showCard({ status: 'error', speech: e.message, card: { type: 'error', title: 'Mic error' }, results: [] })
            break
          }
          if (res.reason === 'aborted') break
          if (res.reason === 'no-speech' || !res.text) {
            if (pendingRef.current) {
              pendingRef.current = null
              setResp(null)
            }
            setTranscript('')
            if (handsFreeRef.current) next = { wake: true }
            continue
          }
          text = res.text
          confidence = res.confidence
          if (opts.wake) {
            const m = text.match(WAKE_RE)
            if (!m) {
              next = { wake: true } // ignore counter chatter without the wake phrase
              continue
            }
            text = text.slice(m.index + m[0].length).replace(/^[\s,.:।]+/, '')
            if (!text) {
              next = { timeoutMs: 8000 } // just the wake phrase -> now listen for the command
              continue
            }
          }
        }
        const r = await runCommand(text, confidence)
        if (bargeInRef.current) {
          bargeInRef.current = false
          next = {}
          continue
        }
        if (r.listen_again) next = { timeoutMs: r.listen_timeout_ms || 8000 }
        else if (handsFreeRef.current) next = { wake: true }
      }
    } finally {
      busyRef.current = false
      setMic('idle')
    }
  }

  const waitIdle = async () => {
    for (let i = 0; i < 40 && busyRef.current; i++) await sleep(50)
  }

  // ---------------------------------------------------------- handlers --
  const onMicPress = async () => {
    if (!unlocked.current) {
      unlockTTS()
      unlocked.current = true
    }
    const s = stateRef.current
    if (s === 'listening') return listenerRef.current?.stop()
    if (s === 'speaking') {
      bargeInRef.current = true
      return stopSpeaking()
    }
    if (s === 'processing') return
    cycle({})
  }

  const sendText = async (text) => {
    if (!text.trim()) return
    listenerRef.current?.abort()
    stopSpeaking()
    await waitIdle()
    cycle({ text: text.trim() })
  }

  const onUndo = async (commandId) => {
    listenerRef.current?.abort()
    await waitIdle()
    try {
      const r = await api.undo(commandId)
      pendingRef.current = null
      showCard(r)
      refresh()
      speak(r.speech)
    } catch (e) {
      toast(e.message)
    }
  }

  const toggleHandsFree = async () => {
    if (!unlocked.current) {
      unlockTTS()
      unlocked.current = true
    }
    const v = !handsFreeRef.current
    handsFreeRef.current = v
    setHandsFree(v)
    if (v) {
      toast('Hands-free ON — “Vocal Vault” bol ke command dein')
      if (!busyRef.current) cycle({ wake: true })
    } else {
      listenerRef.current?.abort()
      toast('Hands-free OFF')
    }
  }

  // Space bar = mic (desktop demo)
  useEffect(() => {
    const onKey = (e) => {
      if (e.code === 'Space' && !['INPUT', 'TEXTAREA'].includes(document.activeElement?.tagName)) {
        e.preventDefault()
        onMicPress()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })

  const reminderLinks = Object.fromEntries((summary?.reminders || []).map((r) => [r.id, r.whatsapp_url]))
  const pendingRestock = ledger.restock.filter((r) => !r.ordered).length

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <img src="/logo.svg" alt="" width="30" height="30" />
          <span>Vocal Vault</span>
        </div>
        <button className="stat-chip" onClick={() => setSheetOpen(true)}>
          <small>Aaj ka udhaar</small>
          <b>{rupee(summary?.credit_total)}</b>
        </button>
        <button className="stat-chip blue" onClick={() => setTab('restock')}>
          <small>Restock</small>
          <b>{summary?.restock_count ?? pendingRestock}</b>
        </button>
      </header>

      {backendErr && (
        <div className="banner">⚠️ {backendErr}. Check <code>VITE_API_URL</code> and backend <code>DATABASE_URL</code>.</div>
      )}
      {health && !health.llm_configured && !backendErr && (
        <div className="banner soft">Offline parser mode — add <code>LLM_API_KEY</code> for best Hinglish accuracy.</div>
      )}

      <nav className="tabs">
        <button className={tab === 'ledger' ? 'active' : ''} onClick={() => setTab('ledger')}>
          Khata <span className="count">{ledger.customers.length}</span>
        </button>
        <button className={tab === 'restock' ? 'active' : ''} onClick={() => setTab('restock')}>
          Restock <span className="count">{pendingRestock}</span>
        </button>
      </nav>

      <main className="feed">
        {tab === 'ledger' ? (
          <LedgerTab
            customers={ledger.customers}
            transactions={ledger.transactions}
            onChanged={refresh}
            highlightId={highlight}
            reminderLinks={reminderLinks}
          />
        ) : (
          <RestockTab items={ledger.restock} summary={summary} onChanged={refresh} toast={toast} />
        )}
      </main>

      <div className="card-slot">
        <ConfirmCard
          resp={resp}
          progressKey={cardKey}
          onUndo={onUndo}
          onChoose={(o) => sendText(o.name)}
          onClose={() => {
            setResp(null)
            if (resp?.status === 'ask') pendingRef.current = null
          }}
        />
      </div>

      {typing && (
        <form
          className="type-bar"
          onSubmit={(e) => {
            e.preventDefault()
            sendText(typed)
            setTyped('')
          }}
        >
          <input
            autoFocus
            value={typed}
            onChange={(e) => setTyped(e.target.value)}
            placeholder="Type karein: Sharma ji ke 180 udhaar likh do"
          />
          <button className="btn" type="submit">Bhejo</button>
        </form>
      )}

      <MicButton
        state={micState}
        transcript={transcript}
        analyser={analyser}
        onPress={onMicPress}
        onKeyboard={() => setTyping((t) => !t)}
        handsFree={handsFree}
        onToggleHandsFree={toggleHandsFree}
        sttMode={activeMode()}
      />

      {sheetOpen && <SummarySheet summary={summary} onClose={() => setSheetOpen(false)} toast={toast} />}
      {toastMsg && <div className="toast">{toastMsg}</div>}
    </div>
  )
}
