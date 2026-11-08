import clsx from "clsx";
import { Square, Volume2 } from "lucide-react";
import { useEffect, useRef } from "react";
import { useSpeechSynthesis, type SpeechAccent } from "../hooks/useSpeechSynthesis";

const BUTTONS: { accent: SpeechAccent; label: string; lang: string }[] = [
  { accent: "uk", label: "英音", lang: "en-GB" },
  { accent: "us", label: "美音", lang: "en-US" },
];

const clean = (value?: string) => (value ?? "").trim();

/** 英/美音标 + 浏览器本地朗读按钮；两个音标都缺失时回退到旧版通用音标。 */
export function WordPhonetics({
  word,
  phonetic,
  phoneticUk,
  phoneticUs,
  align = "left",
  className,
}: {
  word: string;
  phonetic?: string;
  phoneticUk?: string;
  phoneticUs?: string;
  align?: "left" | "center";
  className?: string;
}) {
  const { supported, speaking, accentFallback, error, speak, stop } = useSpeechSynthesis();
  const previousWord = useRef(word);
  useEffect(() => {
    if (previousWord.current !== word) {
      previousWord.current = word;
      stop();
    }
  }, [word, stop]);

  const uk = clean(phoneticUk);
  const us = clean(phoneticUs);
  const common = clean(phonetic);
  const showCommon = !uk && !us && Boolean(common);
  const unsupportedHint = "当前浏览器不支持语音";

  return <div className={clsx("space-y-1.5", className)}>
    <div className={clsx("flex flex-wrap items-center gap-x-4 gap-y-2", align === "center" && "justify-center")}>
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        {uk && <span className="inline-flex items-baseline gap-1"><span className="text-[13px] text-muted">英</span><span lang="en" className="text-sm text-text">/{uk}/</span></span>}
        {us && <span className="inline-flex items-baseline gap-1"><span className="text-[13px] text-muted">美</span><span lang="en" className="text-sm text-text">/{us}/</span></span>}
        {showCommon && <span className="inline-flex items-baseline gap-1"><span className="text-[13px] text-muted">通用音标</span><span lang="en" className="text-sm text-text">/{common}/</span></span>}
        {!uk && !us && !common && <span className="text-[13px] text-muted">暂无音标</span>}
      </div>
      <div className="flex items-center gap-1.5" title={!supported ? unsupportedHint : undefined}>
        {BUTTONS.map(({ accent, label, lang }) => {
          const active = speaking === accent;
          const title = !supported ? unsupportedHint : active ? `停止${label}朗读` : `朗读${label}发音（${lang}）`;
          return <button
            key={accent}
            type="button"
            disabled={!supported || !word.trim()}
            aria-pressed={active}
            aria-label={title}
            title={title}
            onClick={() => { if (active) stop(); else speak(word, accent); }}
            className={clsx(
              "inline-flex h-9 items-center justify-center gap-1 rounded-control border px-3 text-[13px] transition-[background-color,border-color,color] duration-150 ease-out active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-45 disabled:active:scale-100",
              active ? "border-accent bg-surface text-text" : "border-control bg-ground text-muted",
            )}
          >
            {active ? <Square size={13} aria-hidden="true" /> : <Volume2 size={13} aria-hidden="true" />}
            {label}
          </button>;
        })}
      </div>
    </div>
    {accentFallback && speaking && <p role="status" className="text-[13px] text-muted">使用本机英语语音，口音可能不同</p>}
    {error && <p role="status" aria-live="polite" className="text-[13px] text-warning">{error}</p>}
    {!supported && <p className="text-[13px] text-muted">{unsupportedHint}，可安装系统英语语音包或更换浏览器。</p>}
  </div>;
}
