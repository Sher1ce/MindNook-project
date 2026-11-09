import type { ReactNode } from "react";

export function PageHeader({ title, description, actions, level = "h1" }: { title: string; description?: string; actions?: ReactNode; level?: "h1" | "h2" }) {
  const Heading = level;
  return (
    <header className="page-heading animate-fade-up">
      <div className="min-w-0">
        <Heading className="max-w-[36ch] break-words text-2xl font-normal text-text">{title}</Heading>
        {description && <p className="mt-1 text-[13px] text-muted">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </header>
  );
}
