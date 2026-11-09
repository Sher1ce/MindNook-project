import { useId, useState } from "react";
import { GraduationCap, MessageCircle, PencilLine, Sparkles } from "lucide-react";
import { api } from "../../api/client";
import type { LearningAssistant } from "../../api/types";
import { assistantStyleLabels } from "../../utils/learning";
import { Badge } from "../Badge";
import { Button } from "../Button";
import { Card } from "../Card";
import { Modal } from "../Modal";
import { useToast } from "../Toast";

export function AssistantCard({
  subjectId,
  subjectName,
  assistant,
  onUpdated,
  onAsk,
}: {
  subjectId: string;
  subjectName: string;
  assistant: LearningAssistant | null;
  onUpdated: (assistant: LearningAssistant) => void;
  onAsk: () => void;
}) {
  const toast = useToast();
  const personaId = useId();
  const contractId = useId();
  const [editing, setEditing] = useState(false);
  const [persona, setPersona] = useState("");
  const [contract, setContract] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const styles = assistantStyleLabels(assistant?.style);
  const personaText = assistant?.persona?.trim();

  function openEditor() {
    setPersona(assistant?.persona ?? "");
    setContract(assistant?.contract ?? "");
    setError("");
    setEditing(true);
  }

  async function save() {
    if (saving) return;
    setSaving(true);
    setError("");
    try {
      const updated = await api.updateLearningAssistant(subjectId, {
        persona: persona.trim(),
        contract: contract.trim(),
      });
      onUpdated(updated);
      setEditing(false);
      toast("助教人设已保存", "success");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "保存失败，请稍后重试。");
    } finally {
      setSaving(false);
    }
  }

  return (
    <>
      <Card className="min-w-0">
        <div className="flex items-start gap-3">
          <span
            aria-hidden="true"
            className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full border border-line bg-surface text-accent"
          >
            <GraduationCap size={20} />
          </span>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-sm font-semibold text-text">学科助教</h2>
              {assistant && (
                <span className="num text-[11px] text-muted">v{assistant.version}</span>
              )}
            </div>
            <p className="mt-1 break-words text-[13px] leading-5 text-muted">
              {personaText || "还没有人设。告诉助教你希望被怎样讲解、怎样练习。"}
            </p>
          </div>
        </div>

        {!!styles.length && (
          <div className="mt-3 flex flex-wrap gap-1.5">
            {styles.map((label) => (
              <Badge key={label}>{label}</Badge>
            ))}
          </div>
        )}

        {assistant?.contract?.trim() && (
          <div className="mt-3 rounded-row bg-surface px-3 py-2.5">
            <p className="text-[11px] font-medium text-muted">教法契约</p>
            <p className="mt-1 line-clamp-3 break-words text-[13px] leading-5 text-text">
              {assistant.contract.trim()}
            </p>
          </div>
        )}

        <div className="mt-4 flex flex-wrap gap-2">
          <Button
            className="min-h-11 !px-3"
            variant="secondary"
            onClick={openEditor}
          >
            <PencilLine size={15} aria-hidden="true" />
            编辑人设
          </Button>
          <Button className="min-h-11 !px-3" variant="ghost" onClick={onAsk}>
            <MessageCircle size={15} aria-hidden="true" />
            问助教
          </Button>
        </div>
      </Card>

      {editing && (
        <Modal title="编辑助教人设" onClose={() => setEditing(false)}>
          <form
            className="space-y-5"
            onSubmit={(event) => {
              event.preventDefault();
              void save();
            }}
          >
            <div className="rounded-row bg-surface px-4 py-3">
              <p className="flex items-center gap-2 text-[13px] font-medium text-text">
                <Sparkles size={15} aria-hidden="true" className="text-accent" />
                {subjectName}
              </p>
              <p className="mt-1 text-[13px] leading-5 text-muted">
                人设与契约会随这门学科的每次学习一起交给助教。想先聊聊教学方式，可以关闭这里后点「和助教确定教法」。
              </p>
            </div>
            <div>
              <label htmlFor={personaId} className="mb-1.5 block text-sm font-medium text-text">
                助教人设
              </label>
              <textarea
                id={personaId}
                className="min-h-32 w-full"
                maxLength={4000}
                value={persona}
                disabled={saving}
                onChange={(event) => setPersona(event.target.value)}
                placeholder="例如：先问我思路，再给最小提示；喜欢用 Go 与 C 的对比举例。"
              />
            </div>
            <div>
              <label htmlFor={contractId} className="mb-1.5 block text-sm font-medium text-text">
                教法契约
              </label>
              <textarea
                id={contractId}
                className="min-h-28 w-full"
                maxLength={4000}
                value={contract}
                disabled={saving}
                onChange={(event) => setContract(event.target.value)}
                placeholder="例如：每块先讲 5 分钟，出 2 道题；答错先提示，不直接给答案。"
              />
            </div>
            {!!styles.length && (
              <div>
                <p className="mb-2 text-sm font-medium text-text">当前风格</p>
                <div className="flex flex-wrap gap-1.5">
                  {styles.map((label) => (
                    <Badge key={label}>{label}</Badge>
                  ))}
                </div>
              </div>
            )}
            {error && (
              <p role="alert" className="break-words text-sm text-negative">
                {error}
              </p>
            )}
            <div className="flex flex-wrap justify-end gap-2">
              <Button variant="secondary" disabled={saving} onClick={() => setEditing(false)}>
                取消
              </Button>
              <Button type="submit" busy={saving}>
                保存人设
              </Button>
            </div>
          </form>
        </Modal>
      )}
    </>
  );
}
