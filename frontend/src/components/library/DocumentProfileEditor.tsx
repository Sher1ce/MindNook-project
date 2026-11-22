import { useCallback, useEffect, useState } from "react";
import { Check } from "lucide-react";
import { api, ApiError } from "../../api/client";
import type { DocumentProfileView } from "../../api/types";
import { Button } from "../Button";
import { useToast } from "../Toast";
import { DOCUMENT_ROLE_OPTIONS, DOCUMENT_STAGE_OPTIONS } from "../wisdom/wisdomLabels";

interface DocumentProfileEditorProps {
  documentId: string;
}

/** 资料库右侧预览抽屉：极简「学习用途与考试阶段」备注块，与智慧库实时同步。 */
export function DocumentProfileEditor({ documentId }: DocumentProfileEditorProps) {
  const toast = useToast();
  const [profile, setProfile] = useState<DocumentProfileView | null>(null);
  const [role, setRole] = useState("unknown");
  const [stage, setStage] = useState("unknown");
  const [userNote, setUserNote] = useState("");
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);

  const loadProfile = useCallback(async (isActive?: () => boolean) => {
    setLoading(true);
    try {
      const data = await api.getDocumentProfile(documentId);
      if (isActive && !isActive()) return;
      setProfile(data);
      setRole(data.role || "unknown");
      setStage(data.stage || "unknown");
      setUserNote(data.user_note || "");
    } catch {
      // 尚无画像记录时保持默认空白态，允许直接保存创建
    } finally {
      if (!isActive || isActive()) setLoading(false);
    }
  }, [documentId]);

  useEffect(() => {
    let active = true;
    setProfile(null);
    setRole("unknown");
    setStage("unknown");
    setUserNote("");
    void loadProfile(() => active);
    return () => {
      active = false;
    };
  }, [documentId, loadProfile]);

  const dirty =
    (profile?.role ?? "unknown") !== role ||
    (profile?.stage ?? "unknown") !== stage ||
    (profile?.user_note ?? "") !== userNote.trim();

  async function handleSave() {
    setSaving(true);
    try {
      const updated = await api.updateDocumentProfile(documentId, {
        user_note: userNote.trim(),
        role,
        stage,
        ...(profile !== null ? { expected_revision: profile.source_revision } : {}),
      });
      setProfile(updated);
      setRole(updated.role || "unknown");
      setStage(updated.stage || "unknown");
      setUserNote(updated.user_note || "");
      toast("学习用途备注已保存，智慧库将同步参考", "success");
    } catch (error) {
      if (error instanceof ApiError && error.status === 409) {
        toast("资料已更新，正在重新加载最新状态");
        await loadProfile();
      } else {
        toast(error);
      }
    } finally {
      setSaving(false);
    }
  }

  return (
    <section
      aria-label="学习用途与考试阶段"
      className="shrink-0 space-y-2 border-b border-line/60 bg-surface/35 px-5 py-3"
    >
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs font-medium text-text">学习用途与考试阶段</span>
        <span className="text-[11px] text-muted">
          {loading
            ? "读取中…"
            : profile?.user_note || (profile && profile.role !== "unknown")
              ? profile.intent_source === "user_note" || profile.intent_source === "manual"
                ? "已手动标注"
                : "已自动识别"
              : "未标注"}
        </span>
      </div>

      <div className="grid grid-cols-2 gap-2">
        <select
          aria-label="资料用途类型"
          value={role}
          disabled={loading || saving}
          onChange={(e) => setRole(e.target.value)}
          className="h-8 rounded-control border border-control bg-ground px-2 text-xs text-text"
        >
          {DOCUMENT_ROLE_OPTIONS.map((opt) => (
            <option key={opt.value} value={opt.value}>
              {opt.label}
            </option>
          ))}
        </select>

        <select
          aria-label="适用考试阶段"
          value={stage}
          disabled={loading || saving}
          onChange={(e) => setStage(e.target.value)}
          className="h-8 rounded-control border border-control bg-ground px-2 text-xs text-text"
        >
          {DOCUMENT_STAGE_OPTIONS.map((opt) => (
            <option key={opt.value} value={opt.value}>
              {opt.label}
            </option>
          ))}
        </select>
      </div>

      <div className="flex items-center gap-2">
        <input
          type="text"
          aria-label="学习用途备注"
          value={userNote}
          disabled={loading || saving}
          onChange={(e) => setUserNote(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.nativeEvent.isComposing && dirty) {
              e.preventDefault();
              void handleSave();
            }
          }}
          placeholder="如：历年高数半期习题、期末重点讲义…"
          className="h-8 min-w-0 flex-1 rounded-control border border-control bg-ground px-2.5 text-xs text-text"
        />
        <Button
          variant="secondary"
          className="!h-8 !min-h-8 shrink-0 !px-3 text-xs"
          busy={saving}
          disabled={loading || !dirty}
          onClick={() => void handleSave()}
        >
          <Check size={12} aria-hidden="true" />
          保存
        </Button>
      </div>
    </section>
  );
}
