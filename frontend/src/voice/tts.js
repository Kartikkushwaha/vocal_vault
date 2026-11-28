import { TTS_LANGS, TTS_RATE } from '../config'

const synth = typeof window !== 'undefined' ? window.speechSynthesis : null
let voices = []

function loadVoices() {
  voices = synth?.getVoices() || []
}
if (synth) {
  loadVoices()
  synth.onvoiceschanged = loadVoices
}

function pickVoice() {
  if (!voices.length) loadVoices()
  for (const lang of TTS_LANGS) {
    const want = lang.toLowerCase()
    const matches = voices.filter((v) => v.lang.replace('_', '-').toLowerCase() === want)
    if (matches.length) {
      return matches.find((v) => /google|neural|natural|online/i.test(v.name)) || matches[0]
    }
  }
  return voices.find((v) => /^(en|hi)/i.test(v.lang)) || null
}

/** iOS / Safari only allow speech after a user gesture: call once on first tap. */
export function unlockTTS() {
  if (!synth) return
  try {
    const u = new SpeechSynthesisUtterance(' ')
    u.volume = 0
    synth.speak(u)
  } catch { /* ignore */ }
}

export function stopSpeaking() {
  synth?.cancel()
}

/** Speak Hinglish text. Resolves when done (with a safety timeout). */
export function speak(text) {
  return new Promise((resolve) => {
    if (!synth || !text) return resolve()
    synth.cancel()
    const u = new SpeechSynthesisUtterance(text)
    const v = pickVoice()
    if (v) {
      u.voice = v
      u.lang = v.lang
    } else u.lang = TTS_LANGS[0] || 'en-IN'
    u.rate = TTS_RATE
    let done = false
    const end = () => {
      if (done) return
      done = true
      clearTimeout(safety)
      resolve()
    }
    const safety = setTimeout(end, 1500 + text.length * 90)
    u.onend = end
    u.onerror = end
    synth.speak(u)
  })
}

/** Short earcon so the shopkeeper knows the mic is open without looking. */
let audioCtx = null
export function beep(kind = 'start') {
  try {
    const AC = window.AudioContext || window.webkitAudioContext
    audioCtx = audioCtx || new AC()
    const o = audioCtx.createOscillator()
    const g = audioCtx.createGain()
    o.type = 'sine'
    o.frequency.value = kind === 'start' ? 880 : kind === 'ok' ? 660 : 330
    g.gain.setValueAtTime(0.0001, audioCtx.currentTime)
    g.gain.exponentialRampToValueAtTime(0.25, audioCtx.currentTime + 0.02)
    g.gain.exponentialRampToValueAtTime(0.0001, audioCtx.currentTime + 0.15)
    o.connect(g).connect(audioCtx.destination)
    o.start()
    o.stop(audioCtx.currentTime + 0.16)
  } catch { /* ignore */ }
}
