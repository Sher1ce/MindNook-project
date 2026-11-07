export function WordLevels({ levels }: { levels: string[] }) {
  return <span className="flex flex-wrap justify-center gap-4 text-xs">
    {Array.from(new Set(levels.map(level => level.toLowerCase().replace(/[-\s]/g, "")))).map(level => (
      <span key={level} className={`word-level ${level === "cet4" ? "word-level-cet4" : level === "cet6" ? "word-level-cet6" : ""}`}>
        {level.toUpperCase()}
      </span>
    ))}
  </span>;
}
