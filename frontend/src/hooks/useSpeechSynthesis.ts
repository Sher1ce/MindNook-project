import { useCallback, useEffect, useRef, useState } from "react";

export type SpeechAccent = "uk" | "us";

const LANGS: Record<SpeechAccent, string> = { uk: "en-GB", us: "en-US" };
const START_TIMEOUT_MS = 5000;

const normalizeLang = (value: string) => value.replace("_", "-").toLowerCase();
const isLocalEnglish = (voice: SpeechSynthesisVoice) =>
  voice.localService === true && normalizeLang(voice.lang).startsWith("en");

function pickLocalEnglishVoice(voices: SpeechSynthesisVoice[], lang: string) {
  const local = voices.filter(isLocalEnglish);
  const target = normalizeLang(lang);
  return local.find((voice) => normalizeLang(voice.lang) === target)
    ?? local.find((voice) => normalizeLang(voice.lang).split("-")[0] === target.split("-")[0])
    ?? local[0]
    ?? null;
}

/**
 * 浏览器本地朗读。只选 localService 的英语 voice，避免联网 TTS；
 * 每次朗读前取消上一条，卸载/切词时由调用方清理。
 */
export function useSpeechSynthesis() {
  const supported = typeof window !== "undefined"
    && "speechSynthesis" in window
    && typeof window.SpeechSynthesisUtterance === "function"
    && typeof window.speechSynthesis?.speak === "function";
  const [voices, setVoices] = useState<SpeechSynthesisVoice[]>([]);
  const [speaking, setSpeaking] = useState<SpeechAccent | null>(null);
  const [accentFallback, setAccentFallback] = useState(false);
  const [error, setError] = useState("");
  const current = useRef<SpeechSynthesisUtterance | null>(null);
  const startTimer = useRef<ReturnType<typeof setTimeout>>();
  const alive = useRef(true);

  useEffect(() => {
    alive.current = true;
    if (!supported) return () => { alive.current = false; };
    const synth = window.speechSynthesis;
    const updateVoices = () => { if (alive.current) setVoices(synth.getVoices()); };
    updateVoices();
    synth.addEventListener("voiceschanged", updateVoices);
    return () => {
      alive.current = false;
      synth.removeEventListener("voiceschanged", updateVoices);
      clearTimeout(startTimer.current);
      current.current = null;
      try { synth.cancel(); } catch { /* 忽略不同浏览器实现差异 */ }
    };
  }, [supported]);

  const finish = useCallback((utterance: SpeechSynthesisUtterance) => {
    if (current.current !== utterance) return;
    clearTimeout(startTimer.current);
    current.current = null;
    if (alive.current) setSpeaking(null);
  }, []);

  const stop = useCallback(() => {
    clearTimeout(startTimer.current);
    current.current = null;
    if (alive.current) {
      setSpeaking(null);
      setAccentFallback(false);
      setError("");
    }
    if (!supported) return;
    try { window.speechSynthesis.cancel(); } catch { /* 忽略 */ }
  }, [supported]);

  const speak = useCallback((value: string, accent: SpeechAccent) => {
    if (!supported) return false;
    const word = value.trim();
    if (!word) return false;
    const synth = window.speechSynthesis;
    clearTimeout(startTimer.current);
    current.current = null;
    try { synth.cancel(); } catch { /* 取消上一条朗读 */ }
    if (alive.current) {
      setSpeaking(null);
      setAccentFallback(false);
      setError("");
    }

    let utterance: SpeechSynthesisUtterance;
    try { utterance = new SpeechSynthesisUtterance(word); }
    catch { if (alive.current) setError("朗读失败，请重试"); return false; }

    const lang = LANGS[accent];
    const available = synth.getVoices();
    const voice = pickLocalEnglishVoice(available.length ? available : voices, lang);
    utterance.lang = lang;
    if (voice) utterance.voice = voice;
    utterance.volume = 1;
    const fallbackVoice = Boolean(voice && normalizeLang(voice.lang) !== normalizeLang(lang));

    utterance.onstart = () => {
      if (current.current !== utterance) return;
      clearTimeout(startTimer.current);
    };
    utterance.onend = () => finish(utterance);
    utterance.onerror = (event) => {
      finish(utterance);
      if (alive.current && event.error !== "canceled" && event.error !== "interrupted") {
        setError("朗读失败，请重试");
      }
    };

    current.current = utterance;
    setSpeaking(accent);
    setAccentFallback(fallbackVoice);
    startTimer.current = setTimeout(() => {
      if (current.current !== utterance) return;
      try { synth.cancel(); } catch { /* 忽略 */ }
      finish(utterance);
      if (alive.current) setError("朗读失败，请重试");
    }, START_TIMEOUT_MS);

    try {
      synth.speak(utterance);
      return true;
    } catch {
      finish(utterance);
      if (alive.current) setError("朗读失败，请重试");
      return false;
    }
  }, [finish, supported, voices]);

  return { supported, speaking, accentFallback, error, speak, stop };
}
