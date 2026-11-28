import { useEffect, useRef } from 'react'

const LABELS = {
  idle: 'Tap karke boliye',
  listening: 'Sun raha hoon…',
  processing: 'Likh raha hoon…',
  speaking: 'Bol raha hoon…',
}

function Waveform({ analyser, active }) {
  const canvasRef = useRef(null)
  useEffect(() => {
    const c = canvasRef.current
    if (!c) return
    const g = c.getContext('2d')
    let raf
    const bars = 32
    const data = analyser ? new Uint8Array(analyser.frequencyBinCount) : null
    const draw = (t) => {
      const w = (c.width = c.clientWidth * devicePixelRatio)
      const h = (c.height = c.clientHeight * devicePixelRatio)
      g.clearRect(0, 0, w, h)
      if (analyser) analyser.getByteFrequencyData(data)
      const bw = w / bars
      for (let i = 0; i < bars; i++) {
        let v
        if (analyser) v = data[Math.floor((i / bars) * data.length * 0.6)] / 255
        else if (active) v = 0.25 + 0.35 * Math.abs(Math.sin(t / 180 + i * 0.55)) * Math.abs(Math.cos(t / 330 + i))
        else v = 0.06
        const bh = Math.max(3, v * h)
        g.fillStyle = active ? '#ff9933' : '#3a4452'
        g.beginPath()
        if (g.roundRect) g.roundRect(i * bw + bw * 0.2, (h - bh) / 2, bw * 0.6, bh, bw * 0.3)
        else g.rect(i * bw + bw * 0.2, (h - bh) / 2, bw * 0.6, bh)
        g.fill()
      }
      raf = requestAnimationFrame(draw)
    }
    raf = requestAnimationFrame(draw)
    return () => cancelAnimationFrame(raf)
  }, [analyser, active])
  return <canvas ref={canvasRef} className="waveform" aria-hidden="true" />
}

export default function MicButton({ state, transcript, analyser, onPress, onKeyboard, handsFree, onToggleHandsFree, sttMode }) {
  const active = state === 'listening'
  return (
    <div className="mic-dock">
      <div className={`transcript ${transcript ? 'has' : ''}`}>
        {transcript || (handsFree ? '“Vocal Vault…” bol ke shuru karein' : 'Jaise: “Sharma ji ke 180 udhaar likh do”')}
      </div>
      <Waveform analyser={analyser} active={active} />
      <div className="mic-row">
        <button className="side-btn" onClick={onKeyboard} aria-label="Type command">⌨️</button>
        <button
          className={`mic ${state}`}
          onClick={onPress}
          aria-label={LABELS[state]}
        >
          {state === 'processing' ? <span className="spinner" /> : state === 'speaking' ? '🔊' : (
            <svg viewBox="0 0 24 24" width="40" height="40" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round">
              <rect x="9" y="3" width="6" height="11" rx="3" fill="currentColor" />
              <path d="M5 11a7 7 0 0 0 14 0M12 18v3M9 21h6" />
            </svg>
          )}
        </button>
        <button
          className={`side-btn ${handsFree ? 'on' : ''}`}
          onClick={onToggleHandsFree}
          aria-label="Hands-free mode"
          title="Hands-free: wake phrase “Vocal Vault”"
        >
          {handsFree ? '🎧' : '✋'}
        </button>
      </div>
      <div className="mic-label">
        {LABELS[state]} {handsFree && <span className="pill">Hands-free</span>} <span className="mode">{sttMode}</span>
      </div>
    </div>
  )
}
