import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client";
import type { LearnerProfile } from "../api/types";
import { Button } from "./Button";
import { Card } from "./Card";
import { Skeleton } from "./Skeleton";
import { useToast } from "./Toast";

export function LearnerProfilePanel() {
  const toast = useToast();
  const [profile, setProfile] = useState<LearnerProfile | null>(null);
  const [minutes, setMinutes] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);
  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const data = await api.getProfile();
      setProfile(data);
      setMinutes(String(data.daily_minutes));
    } catch {
      setError("档案加载失败，请重试。");
    } finally {
      setLoading(false);
    }
  }, []);
  useEffect(() => { void load(); }, [load]);

  const update = (changes: Partial<LearnerProfile>) => {
    setProfile((current) => current ? { ...current, ...changes } : current);
    setSaved(false);
  };
  const save = async () => {
    if (!profile) return;
    setSaving(true);
    setError("");
    setSaved(false);
    try {
      const result = await api.updateProfile({ ...profile, level: profile.level.trim(), daily_minutes: Number(minutes) });
      setProfile(result);
      setMinutes(String(result.daily_minutes));
      setSaved(true);
      toast("学习者档案已保存", "success");
    } catch {
      setError("保存失败，修改已保留，请重试。");
    } finally {
      setSaving(false);
    }
  };

  return <Card className="mb-6">
    <h2 className="font-semibold" id="learner-profile-heading">学习者档案</h2>
    <p className="mt-2 text-sm text-muted">设置学习目标和讲解偏好，后续对话与解题会据此调整讲解。</p>
    {loading ? <div className="mt-4"><Skeleton /></div> : profile ? (
      <form className="mt-5" aria-labelledby="learner-profile-heading" onSubmit={(event) => { event.preventDefault(); void save(); }}>
        <fieldset disabled={saving} className="grid min-w-0 gap-4 sm:grid-cols-2">
          <legend className="sr-only">学习安排与讲解偏好</legend>
          <label className="grid gap-2 text-sm">学习目标
            <select value={profile.goal} onChange={(event) => update({ goal: event.target.value as LearnerProfile["goal"] })}>
              <option value="期末">期末</option><option value="四六级">四六级</option><option value="考研">考研</option>
            </select>
          </label>
          <label className="grid gap-2 text-sm">当前水平
            <input required maxLength={100} value={profile.level} placeholder="例如：基础薄弱、大学英语四级水平" onChange={(event) => update({ level: event.target.value })} />
          </label>
          <label className="grid gap-2 text-sm">讲解偏好
            <select value={profile.preference} onChange={(event) => update({ preference: event.target.value as LearnerProfile["preference"] })}>
              <option value="先思路">先思路</option><option value="直接答案">直接答案</option>
            </select>
          </label>
          <label className="grid gap-2 text-sm">每日可用分钟
            <input type="number" required min={1} max={1440} step={1} value={minutes} onChange={(event) => { setMinutes(event.target.value); setSaved(false); }} />
          </label>
        </fieldset>
        <div className="mt-5 flex flex-wrap items-center gap-3">
          <Button type="submit" busy={saving} disabled={!profile.level.trim() || !Number.isInteger(Number(minutes)) || Number(minutes) < 1 || Number(minutes) > 1440}>保存档案</Button>
          <span role="status" className="text-sm text-muted">{saved ? "已保存，下次提问即生效" : ""}</span>
        </div>
      </form>
    ) : <Button className="mt-4" variant="secondary" onClick={() => void load()}>重新加载档案</Button>}
    {error && <p role="alert" className="mt-3 text-sm text-warning">{error}</p>}
  </Card>;
}
