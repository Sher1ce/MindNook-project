import { useState } from "react";
import { api } from "../api/client";
import type { Subject } from "../api/types";
import { Button } from "./Button";
import { Modal } from "./Modal";
import { useToast } from "./Toast";

const colors = ["#6366f1", "#3b82f6", "#10b981", "#f59e0b", "#ef4444", "#8b5cf6"];
const icons = ["📘", "📐", "🧮", "🔬", "🧪", "🧬", "💻", "🌍", "📖", "🎨", "🎵", "⚖️"];

export function SubjectModal({ subject, onClose, onSaved }: {
  subject?: Subject;
  onClose: () => void;
  onSaved: (subject: Subject) => void;
}) {
  const toast = useToast();
  const [name, setName] = useState(subject?.name ?? "");
  const [description, setDescription] = useState(subject?.description ?? "");
  const [color, setColor] = useState(subject?.color ?? colors[0]);
  const [icon, setIcon] = useState(subject?.icon ?? icons[0]);
  const [busy, setBusy] = useState(false);
  async function save() {
    if (!name.trim() || busy) return;
    setBusy(true);
    try {
      const body = { name: name.trim(), description: description.trim(), color, icon };
      const saved = subject ? await api.updateSubject(subject.id, body) : await api.createSubject(body);
      onSaved(saved);
      onClose();
    } catch (error) {
      toast(error);
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal title={subject ? "编辑学科" : "新建学科"} onClose={() => !busy && onClose()}>
      <form className="space-y-5" onSubmit={(event) => { event.preventDefault(); void save(); }}>
        <label className="block text-sm">名称（必填）
          <input autoFocus required disabled={busy} className="mt-1 w-full" value={name} onChange={(event) => setName(event.target.value)} />
        </label>
        <label className="block text-sm">描述
          <textarea disabled={busy} className="mt-1 min-h-24 w-full" value={description} onChange={(event) => setDescription(event.target.value)} />
        </label>
        <fieldset disabled={busy}>
          <legend className="mb-2 text-sm">颜色</legend>
          <div className="flex flex-wrap gap-3">
            {colors.map((value) => <button key={value} type="button" aria-label={`颜色 ${value}`} aria-pressed={color === value} onClick={() => setColor(value)} className={`transition-[transform,background-color,border-color,color,opacity] duration-150 ease-out active:scale-[0.98] motion-reduce:transition-none motion-reduce:active:scale-100 disabled:active:scale-100 h-8 w-8 rounded-full border-2 ${color === value ? "border-slate-800 ring-2 ring-slate-200" : "border-transparent"}`} style={{ backgroundColor: value }} />)}
          </div>
        </fieldset>
        <fieldset disabled={busy}>
          <legend className="mb-2 text-sm">图标</legend>
          <div className="grid grid-cols-6 gap-2">
            {icons.map((value) => <button key={value} type="button" aria-label={`图标 ${value}`} aria-pressed={icon === value} onClick={() => setIcon(value)} className={`transition-[transform,background-color,border-color,color,opacity] duration-150 ease-out active:scale-[0.98] motion-reduce:transition-none motion-reduce:active:scale-100 disabled:active:scale-100 rounded-lg border p-2 text-2xl ${icon === value ? "border-indigo-500 bg-indigo-50" : "border-slate-200 hover:bg-slate-50"}`}>{value}</button>)}
          </div>
        </fieldset>
        <div className="flex justify-end gap-2">
          <Button variant="secondary" disabled={busy} onClick={onClose}>取消</Button>
          <Button type="submit" busy={busy} disabled={!name.trim()}>保存</Button>
        </div>
      </form>
    </Modal>
  );
}
