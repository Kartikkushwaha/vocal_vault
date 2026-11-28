const env = import.meta.env

export const API_URL = (env.VITE_API_URL || 'http://localhost:8000').replace(/\/$/, '')
export const STT_MODE = env.VITE_STT_MODE || 'auto' // auto | webspeech | whisper
export const STT_LANG = env.VITE_STT_LANG || 'hi-IN'
export const TTS_LANGS = (env.VITE_TTS_LANGS || 'en-IN,hi-IN').split(',').map((s) => s.trim())
export const TTS_RATE = Number(env.VITE_TTS_RATE || 1.1)

export const SILENCE_MS = 1500 // voice-activity cutoff
export const CARD_MS = 5000 // confirmation card visible time
export const WAKE_RE = /(vocal|vokal|focal|local|वोकल)\s*(vault|volt|wall|walt|bolt|valt|वॉल्ट|वोल्ट|वाल्ट)/i
