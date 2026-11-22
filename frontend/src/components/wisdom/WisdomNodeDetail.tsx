import { Link } from "react-router-dom";
import { BookOpen, Sparkles } from "lucide-react";
import type {
  WisdomLinkOut,
  WisdomMicroCheckPublic,
  WisdomMicroCheckSubmitResponse,
  WisdomNodeView,
} from "../../api/types";
import { Button } from "../Button";
import { MicroCheckCard } from "../chat/MicroCheckCard";
import { WisdomMemoryChain } from "./WisdomMemoryChain";
import { ANCHOR_KIND_LABEL, formatProfileMeta, getSubskillStatusMeta } from "./wisdomLabels";

interface WisdomNodeDetailProps {
  node: WisdomNodeView | null;
  nodes: WisdomNodeView[];
  links: WisdomLinkOut[];
  onSelectNode: (nodeId: string) => void;
  activeCheck: WisdomMicroCheckPublic | null;
  issuingCheck: boolean;
  onIssueMicroCheck: (node: WisdomNodeView, subskillId?: string | null) => void;
  onMicroCheckResult: (result: WisdomMicroCheckSubmitResponse) => void;
  onDismissMicroCheck: () => void;
}

/** 智慧库右栏主阅读卡：AI 知识脉络与真题锚点、细粒度子技能状态、关联记忆链、叠加个人薄弱记忆与内联单步微检验。 */
export function WisdomNodeDetail({
  node,
  nodes,
  links,
  onSelectNode,
  activeCheck,
  issuingCheck,
  onIssueMicroCheck,
  onMicroCheckResult,
  onDismissMicroCheck,
}: WisdomNodeDetailProps) {
  if (!node) {
    return (
      <section className="flex min-h-[360px] min-w-0 flex-1 flex-col items-center justify-center rounded-panel border border-line/60 bg-ground px-6 py-12 text-center">
        <BookOpen size={22} className="mb-2.5 text-muted/60" aria-hidden="true" />
        <p className="text-sm font-medium text-text">选择左侧章节节点查看学科脉络</p>
        <p className="mt-1 text-xs text-muted">若尚未生成脉络，可点击右上角「同步脉络」建立结构。</p>
      </section>
    );
  }

  const orderLabel = String(node.spine_order > 0 ? node.spine_order : 1).padStart(2, "0");

  return (
    <article className="min-w-0 flex-1 space-y-6 rounded-panel border border-line/60 bg-ground p-5 sm:p-6">
      {/* 节点头：序位、标题与轻量「单步微检验」触发 */}
      <header className="flex flex-wrap items-start justify-between gap-3 border-b border-line/60 pb-4">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
            <span className="num">节点 {orderLabel}</span>
            {node.exam_anchor_count > 0 && (
              <>
                <span aria-hidden="true">·</span>
                <span className="num">{node.exam_anchor_count} 处真题/资料锚点</span>
              </>
            )}
          </div>
          <h2 className="mt-1 break-words text-lg font-medium tracking-tight text-text">{node.title}</h2>
        </div>

        <Button
          variant="secondary"
          className="!h-8 !min-h-8 shrink-0 !px-3 text-xs"
          busy={issuingCheck}
          onClick={() => onIssueMicroCheck(node, null)}
        >
          <Sparkles size={13} aria-hidden="true" />
          单步微检验
        </Button>
      </header>

      {/* 内联单步微检验卡片 */}
      {activeCheck && (
        <MicroCheckCard
          check={activeCheck}
          compact
          onResult={onMicroCheckResult}
          onDismiss={onDismissMicroCheck}
        />
      )}

      {/* 区块 1：AI 知识脉络与真题锚点 */}
      <section aria-label="知识脉络与真题锚点" className="space-y-3">
        <h3 className="text-xs font-medium text-muted">知识脉络与真题锚点</h3>
        {node.summary ? (
          <p className="whitespace-pre-wrap text-sm leading-relaxed text-text">{node.summary}</p>
        ) : (
          <p className="text-xs text-muted">暂无节点脉络摘要，同步资料脉络后将自动补全。</p>
        )}

        {node.anchors.length > 0 && (
          <ul className="divide-y divide-line/60 rounded-row border border-line/60 bg-surface/40">
            {node.anchors.map((anchor) => {
              const kindLabel = ANCHOR_KIND_LABEL[anchor.kind] ?? anchor.kind;
              const stageLabel = formatProfileMeta(undefined, anchor.stage);
              return (
                <li key={anchor.id || `${anchor.document_id}-${anchor.locator}`} className="px-3.5 py-2.5 text-xs">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="rounded-control border border-line/70 bg-ground px-1.5 py-0.5 text-[11px] text-muted">
                      {kindLabel}
                    </span>
                    {stageLabel && (
                      <span className="rounded-control border border-line/70 bg-ground px-1.5 py-0.5 text-[11px] text-muted">
                        {stageLabel}
                      </span>
                    )}
                    <Link
                      to={`/library/document/${encodeURIComponent(anchor.document_id)}`}
                      className="min-w-0 truncate font-medium text-text hover:text-accent hover:underline"
                    >
                      {anchor.document_title || "关联资料"}
                    </Link>
                    {anchor.locator && (
                      <span className="num text-muted">{anchor.locator}</span>
                    )}
                    {anchor.question_key && (
                      <span className="num text-muted">· {anchor.question_key}</span>
                    )}
                  </div>
                  {anchor.excerpt && (
                    <p className="mt-1 line-clamp-2 leading-relaxed text-muted">{anchor.excerpt}</p>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </section>

      {/* 区块 2：细粒度子技能状态 */}
      <section aria-label="细粒度子技能状态" className="space-y-3 border-t border-line/60 pt-5">
        <div className="flex items-center justify-between">
          <h3 className="text-xs font-medium text-muted">细粒度子技能状态</h3>
          <span className="num text-xs text-muted">{node.subskills.length} 项</span>
        </div>

        {node.subskills.length === 0 ? (
          <p className="rounded-row border border-line/60 bg-surface/35 px-3.5 py-3 text-xs text-muted">
            当前节点尚无拆解子技能，随学习与微检验沉淀后将在此展示。
          </p>
        ) : (
          <ul className="space-y-2.5">
            {node.subskills.map((skill) => {
              const meta = getSubskillStatusMeta(skill.status);
              return (
                <li
                  key={skill.id}
                  className="rounded-row border border-line/60 bg-surface/35 px-4 py-3 transition-colors duration-200 hover:border-line"
                >
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-sm font-medium text-text">{skill.title}</span>
                        {skill.operation && (
                          <span className="rounded-control border border-line/70 bg-ground px-1.5 py-0.5 text-[11px] text-muted">
                            {skill.operation}
                          </span>
                        )}
                      </div>
                      {skill.condition_desc && (
                        <p className="mt-1 text-xs leading-relaxed text-muted">
                          适用条件：{skill.condition_desc}
                        </p>
                      )}
                    </div>

                    <div className="flex shrink-0 items-center gap-2">
                      <span className={`inline-flex items-center gap-1.5 rounded-control px-2 py-0.5 text-xs ${meta.badgeClass}`}>
                        <span className={`h-1.5 w-1.5 rounded-full ${meta.dotClass}`} aria-hidden="true" />
                        {meta.label}
                      </span>
                      <button
                        type="button"
                        disabled={issuingCheck}
                        onClick={() => onIssueMicroCheck(node, skill.id)}
                        className="rounded-control border border-line/70 bg-ground px-2 py-0.5 text-xs text-muted transition-colors duration-200 hover:border-control hover:text-text disabled:opacity-45"
                      >
                        测一题
                      </button>
                    </div>
                  </div>

                  {skill.error_signatures.length > 0 && (
                    <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
                      <span className="text-[11px] text-muted">常见失误：</span>
                      {skill.error_signatures.map((sig, idx) => (
                        <span
                          key={`${skill.id}-sig-${idx}`}
                          className="rounded-control border border-line/70 bg-ground px-2 py-0.5 text-[11px] text-muted"
                        >
                          {sig}
                        </span>
                      ))}
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </section>

      {/* 区块 3：从线性主干延伸出的 1-hop 关联记忆链 */}
      <WisdomMemoryChain
        nodeId={node.id}
        nodes={nodes}
        links={links}
        onSelectNode={onSelectNode}
      />

      {/* 区块 4：叠加个人薄弱记忆与加急记录 */}
      <section aria-label="个人薄弱记忆与加急记录" className="space-y-3 border-t border-line/60 pt-5">
        <div className="flex items-center justify-between">
          <h3 className="text-xs font-medium text-muted">叠加个人薄弱记忆与加急记录</h3>
          <span className="num text-xs text-muted">{node.memories.length} 条</span>
        </div>

        {node.memories.length === 0 ? (
          <p className="rounded-row border border-line/60 bg-surface/35 px-3.5 py-3 text-xs text-muted">
            本节点暂无叠加薄弱记忆记录。
          </p>
        ) : (
          <ul className="divide-y divide-line/60 rounded-row border border-line/60 bg-surface/35">
            {node.memories.map((mem) => {
              const urgent = mem.urgency === "urgent";
              return (
                <li key={mem.id} className="px-4 py-3">
                  <div className="flex flex-wrap items-center gap-2">
                    {urgent && (
                      <span className="badge-negative inline-flex items-center rounded-control px-1.5 py-0.5 text-[11px] font-medium">
                        加急
                      </span>
                    )}
                    <span className="text-sm font-medium text-text">{mem.title || "薄弱记录"}</span>
                    {mem.error_tag && (
                      <span className="text-xs text-muted">#{mem.error_tag}</span>
                    )}
                  </div>
                  <p className="mt-1 whitespace-pre-wrap text-xs leading-relaxed text-muted">{mem.summary}</p>
                </li>
              );
            })}
          </ul>
        )}
      </section>
    </article>
  );
}
