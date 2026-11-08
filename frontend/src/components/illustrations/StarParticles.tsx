import type { CSSProperties } from "react";
import { StarBurst } from "./StarBurst";

const PARTICLES: { dx: number; dy: number; rot: number; color: string; size: number }[] = [
  { dx: -104, dy: -58, rot: -70, color: "var(--star, #ffca3a)", size: 16 },
  { dx: -62, dy: -96, rot: -30, color: "var(--illus-blue, #1cb0f6)", size: 12 },
  { dx: -18, dy: -116, rot: 20, color: "var(--illus-yellow, #ffc800)", size: 14 },
  { dx: 42, dy: -104, rot: 60, color: "var(--illus-green, #58cc02)", size: 12 },
  { dx: 98, dy: -62, rot: -45, color: "var(--star, #ffca3a)", size: 18 },
  { dx: 118, dy: -8, rot: 30, color: "var(--illus-purple, #ce82ff)", size: 12 },
  { dx: -116, dy: 2, rot: 45, color: "var(--illus-green, #58cc02)", size: 12 },
  { dx: -74, dy: 54, rot: -20, color: "var(--illus-yellow, #ffc800)", size: 14 },
  { dx: 66, dy: 62, rot: 80, color: "var(--illus-blue, #1cb0f6)", size: 12 },
  { dx: 108, dy: 36, rot: -60, color: "var(--star, #ffca3a)", size: 14 },
];

/** 完成时的星星粒子：纯 CSS 位移/淡出，只在卡通皮肤里挂载。 */
export function StarParticles({ className }: { className?: string }) {
  return (
    <span aria-hidden="true" className={`star-particles ${className ?? ""}`}>
      {PARTICLES.map((particle, index) => (
        <span
          key={index}
          className="star-particle"
          style={{
            "--dx": `${particle.dx}px`,
            "--dy": `${particle.dy}px`,
            "--rot": `${particle.rot}deg`,
            "--i": index,
          } as CSSProperties}
        >
          <StarBurst size={particle.size} color={particle.color} outlined={false} />
        </span>
      ))}
    </span>
  );
}
