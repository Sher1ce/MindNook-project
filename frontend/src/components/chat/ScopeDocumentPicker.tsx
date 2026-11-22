import { useMemo, useState } from "react";
import { Check, Pencil, X } from "lucide-react";
import { api, ApiError } from "../../api/client";
import type { Document, DocumentProfileView, DocumentRole, DocumentStage } from "../../api/types";
import { useToast } from "../Toast";
import { QUICK_STAGE_PRESETS, formatProfileMeta } from "../wisdom/wisdomLabels";

interface ScopeDocumentPickerProps {
  documents: Document[];
  value: string[];
  onChange: (ids: string[]) => void;
  disabled?: boolean;
}

function matchPresetKey(role?: string | null, stage?: string | null): string {
  if (role === "midterm_exam" || stage === "midterm") return "midterm";
  if (role === "final_exam" || stage === "final") return "final";
  if (role === "lecture") return "lecture";
  if (role === "exercise") return "exercise";
  return "";
}

/** 首页输入框资料选择弹层：支持勾选检索范围，并为每份资料提供轻量「备注用途」内联标注。 */
export function ScopeDocumentPicker({ documents, value, onChange, disabled }: ScopeDocumentPickerProps) {
  const toast = useToast();
  const [search, setSearch] = useState("");
  const [profiles, setProfiles] = useState<Record<string, DocumentProfileView>>({});
  const [editingId, setEditingId] = useState<string | null>(null);
  const [noteDraft, setNoteDraft] = useState("");
  const [presetKey, setPresetKey] = useState("");
  const [loadingProfileId, setLoadingProfileId] = useState<string | null>(null);
  const [savingId, setSavingId] = useState<string | null>(null);

  const filtered = useMemo(() => {
    const keyword = search.trim().toLocaleLowerCase();
    if (!keyword) return documents;
    return documents.filter((doc) => {
      const hay = `${doc.subject_name ?? ""} ${doc.title}`.toLocaleLowerCase();
      return hay.includes(keyword);
    });
  }, [documents, search]);

  function toggle(docId: string) {
    if (disabled) return;
    onChange(value.includes(docId) ? value.filter((id) => id !== docId) : [...value, docId]);
  }

  async function openNoteEditor(docId: string) {
    if (editingId === docId) {
      setEditingId(null);
      return;
    }
    setEditingId(docId);
    const cached = profiles[docId];
    if (cached) {
      setNoteDraft(cached.user_note || "");
      setPresetKey(matchPresetKey(cached.role, cached.stage));
      return;
    }
    setNoteDraft("");
    setPresetKey("");
    setLoadingProfileId(docId);
    try {
      const profile = await api.getDocumentProfile(docId);
      setProfiles((prev) => ({ ...prev, [docId]: profile }));
      setNoteDraft(profile.user_note || "");
      setPresetKey(matchPresetKey(profile.role, profile.stage));
    } catch {
      // 未建立画像时保持空白草稿，允许直接标注保存
    } finally {
      setLoadingProfileId((cur) => (cur === docId ? null : cur));
    }
  }

  async function saveProfile(docId: string) {
    const preset = QUICK_STAGE_PRESETS.find((item) => item.key === presetKey);
    const cached = profiles[docId];
    const role: DocumentRole | string = preset?.role ?? cached?.role ?? "unknown";
    const stage: DocumentStage | string = preset?.stage ?? cached?.stage ?? "unknown";
    setSavingId(docId);
    try {
      const updated = await api.updateDocumentProfile(docId, {
        user_note: noteDraft.trim(),
        role,
        stage,
        ...(cached ? { expected_revision: cached.source_revision } : {}),
      });
      setProfiles((prev) => ({ ...prev, [docId]: updated }));
      setEditingId(null);
      toast("资料用途备注已保存", "success");
    } catch (error) {
      if (error instanceof ApiError && error.status === 409) {
        toast("资料已更新，正在重新加载最新状态");
        try {
          const latest = await api.getDocumentProfile(docId);
          setProfiles((prev) => ({ ...prev, [docId]: latest }));
          setNoteDraft(latest.user_note || "");
          setPresetKey(matchPresetKey(latest.role, latest.stage));
        } catch {
          // 忽略重新加载失败
        }
      } else {
        toast(error);
      }
    } finally {
      setSavingId(null);
    }
  }

  return (
    <div className="space-y-2">
      <div className="flex items-center gap-2">
        <input
          type="search"
          aria-label="搜索参考资料"
          value={search}
          disabled={disabled}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="搜索资料标题…"
          className="h-8 min-w-0 flex-1 rounded-control border border-control bg-ground px-2.5 text-xs"
        />
        <button
          type="button"
          disabled={disabled || !documents.length}
          onClick={() => onChange(documents.map((doc) => doc.id))}
          className="text-xs text-muted transition-colors hover:text-text disabled:opacity-40"
        >
          全选
        </button>
        <button
          type="button"
          disabled={disabled || !value.length}
          onClick={() => onChange([])}
          className="text-xs text-muted transition-colors hover:text-text disabled:opacity-40"
        >
          清空
        </button>
      </div>

      <div role="group" aria-label="选择参考资料" className="max-h-60 space-y-1 overflow-y-auto overscroll-contain pr-0.5">
        {filtered.map((doc) => {
          const checked = value.includes(doc.id);
          const profile = profiles[doc.id];
          const metaTag = profile ? formatProfileMeta(profile.role, profile.stage) : "";
          const isEditing = editingId === doc.id;
          return (
            <div
              key={doc.id}
              className={`rounded-row border transition-colors duration-200 ${
                checked ? "border-line/90 bg-surface/80" : "border-transparent hover:bg-surface/50"
              }`}
            >
              <div className="flex items-center gap-2 px-2 py-1.5">
                <label className="flex min-w-0 flex-1 cursor-pointer items-center gap-2">
                  <input
                    type="checkbox"
                    checked={checked}
                    disabled={disabled}
                    onChange={() => toggle(doc.id)}
                    className="shrink-0 accent-accent"
                  />
                  <span className="min-w-0 flex-1 truncate text-xs text-text" title={doc.title}>
                    {doc.subject_name && <span className="text-muted">{doc.subject_name} · </span>}
                    {doc.title}
                  </span>
                </label>
                {profile && (profile.user_note || metaTag) && (
                  <span
                    className="hidden max-w-[140px] truncate rounded-control bg-ground px-1.5 py-0.5 text-[11px] text-muted sm:inline-block"
                    title={profile.user_note || metaTag}
                  >
                    {profile.user_note ? `${profile.user_note}${metaTag ? ` · ${metaTag}` : ""}` : metaTag}
                  </span>
                )}
                <button
                  type="button"
                  disabled={disabled}
                  title="备注用途与考试阶段"
                  aria-label={`备注用途：${doc.title}`}
                  onClick={() => void openNoteEditor(doc.id)}
                  className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-control transition-colors duration-200 ${
                    isEditing
                      ? "bg-ground text-accent"
                      : "text-muted hover:bg-ground hover:text-text"
                  }`}
                >
                  <Pencil size={12} />
                </button>
              </div>

              {isEditing && (
                <div className="space-y-2 border-t border-line/60 bg-ground/75 px-2.5 py-2">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="text-[11px] text-muted">用途阶段：</span>
                    {QUICK_STAGE_PRESETS.map((preset) => {
                      const active = presetKey === preset.key;
                      return (
                        <button
                          key={preset.key}
                          type="button"
                          onClick={() => setPresetKey(active ? "" : preset.key)}
                          className={`rounded-control border px-2 py-0.5 text-[11px] transition-colors duration-200 ${
                            active
                              ? "border-accent bg-active font-medium text-text"
                              : "border-line/70 bg-ground text-muted hover:border-control hover:text-text"
                          }`}
                        >
                          {preset.label}
                        </button>
                      );
                    })}
                  </div>
                  <div className="flex items-center gap-1.5">
                    <input
                      type="text"
                      value={noteDraft}
                      disabled={loadingProfileId === doc.id || savingId === doc.id}
                      onChange={(e) => setNoteDraft(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter" && !e.nativeEvent.isComposing) {
                          e.preventDefault();
                          void saveProfile(doc.id);
                        } else if (e.key === "Escape") {
                          setEditingId(null);
                        }
                      }}
                      placeholder={loadingProfileId === doc.id ? "读取备注中…" : "如：历年高数半期习题"}
                      className="h-7 min-w-0 flex-1 rounded-control border border-control bg-ground px-2 text-xs"
                    />
                    <button
                      type="button"
                      disabled={savingId === doc.id || loadingProfileId === doc.id}
                      aria-label="保存用途备注"
                      onClick={() => void saveProfile(doc.id)}
                      className="inline-flex h-7 items-center gap-1 rounded-control bg-accent px-2 text-[11px] font-medium text-accent-ink transition-opacity hover:opacity-90 disabled:opacity-50"
                    >
                      <Check size={12} />
                      保存
                    </button>
                    <button
                      type="button"
                      aria-label="取消编辑"
                      onClick={() => setEditingId(null)}
                      className="flex h-7 w-7 items-center justify-center rounded-control text-muted hover:bg-surface hover:text-text"
                    >
                      <X size={12} />
                    </button>
                  </div>
                </div>
              )}
            </div>
          );
        })}
        {!filtered.length && (
          <p className="py-4 text-center text-xs text-muted">
            {documents.length ? "没有匹配的资料" : "暂无资料，可先前往资料库上传"}
          </p>
        )}
      </div>
    </div>
  );
}
