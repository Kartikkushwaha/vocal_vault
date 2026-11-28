import { api } from '../api'
import { SILENCE_MS, STT_LANG, STT_MODE } from '../config'

const SR = typeof window !== 'undefined' ? window.SpeechRecognition || window.webkitSpeechRecognition : null

export const webSpeechSupported = () => !!SR
export const whisperSupported = () =>
  typeof window !== 'undefined' && !!navigator.mediaDevices?.getUserMedia && typeof window.MediaRecorder !== 'undefined'

export function activeMode() {
  if (STT_MODE === 'whisper') return whisperSupported() ? 'whisper' : SR ? 'webspeech' : 'none'
  if (STT_MODE === 'webspeech') return SR ? 'webspeech' : whisperSupported() ? 'whisper' : 'none'
  return SR ? 'webspeech' : whisperSupported() ? 'whisper' : 'none'
}

/**
 * Start listening. Returns a controller:
 *   { result: Promise<{text, confidence, reason}>, stop(), abort() }
 * reason: 'ok' | 'no-speech' | 'aborted'
 * Options: timeoutMs (no speech -> give up), onInterim(text), onAnalyser(analyserNode|null)
 */
export function listen(opts = {}) {
  const mode = activeMode()
  if (mode === 'webspeech') return listenWebSpeech(opts)
  if (mode === 'whisper') return listenWhisper(opts)
  return {
    result: Promise.reject(new Error('Is browser mein mic support nahi hai. Chrome use karein.')),
    stop() {},
    abort() {},
  }
}

// ------------------------------------------------------------ Web Speech --
function listenWebSpeech({ timeoutMs = 10000, onInterim, onAnalyser } = {}) {
  const rec = new SR()
  rec.lang = STT_LANG
  rec.interimResults = true
  rec.continuous = false
  rec.maxAlternatives = 1

  let finalText = ''
  let confidence = null
  let heardSomething = false
  let settled = false
  let silenceTimer = null
  let resolveFn, rejectFn

  const result = new Promise((res, rej) => {
    resolveFn = res
    rejectFn = rej
  })

  const finish = (reason = 'ok') => {
    if (settled) return
    settled = true
    clearTimeout(silenceTimer)
    clearTimeout(noSpeechTimer)
    const text = finalText.trim()
    resolveFn({ text, confidence, reason: text ? reason : reason === 'aborted' ? 'aborted' : 'no-speech' })
  }

  const noSpeechTimer = setTimeout(() => {
    if (!heardSomething) {
      try { rec.abort() } catch { /* ignore */ }
      finish('no-speech')
    }
  }, timeoutMs)

  rec.onresult = (e) => {
    heardSomething = true
    let interim = ''
    let fin = ''
    for (let i = 0; i < e.results.length; i++) {
      const r = e.results[i]
      if (r.isFinal) {
        fin += r[0].transcript + ' '
        // Android Chrome often reports 0 -> treat as unknown
        confidence = r[0].confidence > 0 ? r[0].confidence : null
      } else interim += r[0].transcript
    }
    finalText = fin
    onInterim?.((fin + interim).trim())
    // our own 1.5 s silence cutoff on top of the browser's endpointing
    clearTimeout(silenceTimer)
    silenceTimer = setTimeout(() => {
      try { rec.stop() } catch { /* ignore */ }
    }, SILENCE_MS)
  }
  rec.onerror = (e) => {
    if (e.error === 'no-speech' || e.error === 'aborted') return finish(e.error === 'aborted' ? 'aborted' : 'no-speech')
    if (settled) return
    settled = true
    clearTimeout(silenceTimer)
    clearTimeout(noSpeechTimer)
    const msg = e.error === 'not-allowed' || e.error === 'service-not-allowed'
      ? 'Mic permission nahi mili. Browser settings mein mic allow karein.'
      : e.error === 'network'
        ? 'Speech service tak network nahi pahunch raha.'
        : `Mic error: ${e.error}`
    rejectFn(new Error(msg))
  }
  rec.onend = () => finish('ok')

  onAnalyser?.(null)
  try {
    rec.start()
  } catch (err) {
    settled = true
    clearTimeout(noSpeechTimer)
    rejectFn(err)
  }

  return {
    result,
    stop: () => { try { rec.stop() } catch { /* ignore */ } },
    abort: () => { try { rec.abort() } catch { /* ignore */ } finish('aborted') },
  }
}

// -------------------------------------------------- Whisper + VAD + NS ----
function pickMime() {
  const types = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4', 'audio/ogg;codecs=opus']
  return types.find((t) => window.MediaRecorder.isTypeSupported?.(t)) || ''
}

function listenWhisper({ timeoutMs = 10000, onInterim, onAnalyser, maxMs = 15000 } = {}) {
  let stopRequested = false
  let aborted = false
  let ctrl = { stop: () => { stopRequested = true }, abort: () => { aborted = true; stopRequested = true } }

  const result = (async () => {
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: { noiseSuppression: true, echoCancellation: true, autoGainControl: true, channelCount: 1 },
    })
    const AC = window.AudioContext || window.webkitAudioContext
    const ctx = new AC()
    const src = ctx.createMediaStreamSource(stream)
    // light high-pass to cut ceiling-fan hum / traffic rumble before analysis
    const hp = ctx.createBiquadFilter()
    hp.type = 'highpass'
    hp.frequency.value = 120
    const analyser = ctx.createAnalyser()
    analyser.fftSize = 1024
    src.connect(hp)
    hp.connect(analyser)
    onAnalyser?.(analyser)

    const mime = pickMime()
    const recorder = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined)
    const chunks = []
    recorder.ondataavailable = (e) => e.data.size && chunks.push(e.data)
    recorder.start(250)
    onInterim?.('…')

    const buf = new Float32Array(analyser.fftSize)
    const t0 = performance.now()
    let floorSum = 0
    let floorN = 0
    let speechStarted = false
    let loudFrames = 0
    let lastVoice = 0

    await new Promise((resolve) => {
      const tick = () => {
        const now = performance.now()
        analyser.getFloatTimeDomainData(buf)
        let sum = 0
        for (let i = 0; i < buf.length; i++) sum += buf[i] * buf[i]
        const rms = Math.sqrt(sum / buf.length)
        if (now - t0 < 400) {
          floorSum += rms
          floorN++
        }
        const floor = floorN ? floorSum / floorN : 0.01
        const thr = Math.max(floor * 3, 0.015)
        if (rms > thr) {
          loudFrames++
          if (loudFrames >= 3) {
            if (!speechStarted) onInterim?.('Sun raha hoon…')
            speechStarted = true
            lastVoice = now
          }
        } else loudFrames = 0

        const silentFor = now - lastVoice
        if (
          stopRequested ||
          (speechStarted && silentFor > SILENCE_MS) ||
          (!speechStarted && now - t0 > timeoutMs) ||
          now - t0 > maxMs
        ) return resolve()
        setTimeout(tick, 50)
      }
      tick()
    })

    const blob = await new Promise((resolve) => {
      recorder.onstop = () => resolve(new Blob(chunks, { type: recorder.mimeType || 'audio/webm' }))
      recorder.stop()
    })
    stream.getTracks().forEach((t) => t.stop())
    onAnalyser?.(null)
    ctx.close().catch(() => {})

    if (aborted) return { text: '', confidence: null, reason: 'aborted' }
    if (!speechStarted) return { text: '', confidence: null, reason: 'no-speech' }
    onInterim?.('Samajh raha hoon…')
    const { text, confidence } = await api.transcribe(blob)
    onInterim?.(text)
    return { text: (text || '').trim(), confidence, reason: text ? 'ok' : 'no-speech' }
  })()

  return { result, stop: () => ctrl.stop(), abort: () => ctrl.abort() }
}
