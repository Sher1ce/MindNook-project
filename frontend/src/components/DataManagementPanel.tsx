// 设置页「数据管理」分区：数据概览、导出、从备份恢复、备份列表。
// 全部走 api.dataPortability（/api/data/*），危险操作（导入/恢复）一律二次确认。
import { useCallback, useEffect, useState, type ChangeEvent } from "react";
import { api } from "../api/client";
import type { BackupEntry, DataCounts, DataImportResult, ExportInfo, ImportPrecheck } from "../api/types";
import { Badge } from "./Badge";
import { Button } from "./Button";
import { Card } from "./Card";
import { ConfirmActionDialog } from "./ConfirmActionDialog";
import { Skeleton } from "./Skeleton";
import { useToast } from "./Toast";

/** 统一危险操作文案：导入前自动备份，失败可回滚。 */
const BACKUP_HINT = "导入前将自动备份当前数据，失败可回滚";

const KIND_LABELS: Record<string, string> = {
  export: "导出包",
  "import-backup": "导入前备份",
  legacy: "旧版备份",
  directory: "目录备份",
};

function formatBytes(bytes: number | null | undefined): string {
  if (typeof bytes !== "number" || !Number.isFinite(bytes) || bytes < 0) return "—";
  if (bytes < 1024) return `${bytes} B`;
  const units = ["KB", "MB", "GB"];
  let value = bytes;
  let unit = "";
  for (const next of units) {
    value /= 1024;
    unit = next;
    if (value < 1024) break;
  }
  return `${value >= 100 ? Math.round(value) : value.toFixed(1)} ${unit}`;
}

function formatTime(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("zh-CN", {
    year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit",
  });
}

function countsText(counts: DataCounts | null | undefined): string {
  if (!counts) return "内容计数未知";
  const parts: string[] = [];
  if (typeof counts.documents === "number") parts.push(`${counts.documents} 份文档`);
  if (typeof counts.subjects === "number") parts.push(`${counts.subjects} 个学科`);
  if (typeof counts.chunks === "number") parts.push(`${counts.chunks} 个知识块`);
  if (typeof counts.uploads_files === "number") parts.push(`${counts.uploads_files} 个文件`);
  return parts.join(" · ") || "内容计数未知";
}

function isPrecheck(result: ImportPrecheck | DataImportResult): result is ImportPrecheck {
  return "dry_run" in result && result.dry_run === true && result.valid === true;
}

function OverviewTile({ label, value, unit }: { label: string; value: string | number; unit?: string }) {
  return (
    <div className="rounded-row border border-line bg-surface px-3 py-3">
      <dt className="text-[13px] text-muted">{label}</dt>
      <dd className="num mt-1 truncate text-lg font-medium text-text" title={`${value}${unit ? ` ${unit}` : ""}`}>
        {value}
        {unit && <span className="ml-1 text-[13px] font-normal text-muted">{unit}</span>}
      </dd>
    </div>
  );
}

function BackupRow({ entry, onRestore }: { entry: BackupEntry; onRestore: () => void }) {
  const label = entry.kind ? KIND_LABELS[entry.kind] ?? entry.kind : "备份";
  return (
    <li className="flex flex-wrap items-center gap-x-3 gap-y-2 px-4 py-3">
      <div className="min-w-0 flex-1 basis-48">
        <p className="truncate text-sm font-medium text-text" title={entry.name}>{entry.name}</p>
        <p className="mt-0.5 text-[13px] leading-5 text-muted">
          {formatTime(entry.created_at)} · {formatBytes(entry.size)}
          {entry.app_version ? ` · ${entry.app_version}` : ""} · {label}
        </p>
      </div>
      <Button
        variant="secondary"
        disabled={!entry.restorable}
        title={entry.restorable ? `从备份「${entry.name}」恢复` : "旧版格式备份暂不支持在线恢复"}
        onClick={onRestore}
      >
        恢复
      </Button>
    </li>
  );
}

export function DataManagementPanel({ siteScoped = false }: { siteScoped?: boolean } = {}) {
  const toast = useToast();
  const [info, setInfo] = useState<ExportInfo | null>(null);
  const [infoLoading, setInfoLoading] = useState(true);
  const [infoError, setInfoError] = useState("");
  const [backups, setBackups] = useState<BackupEntry[] | null>(null);
  const [backupsLoading, setBackupsLoading] = useState(true);
  const [backupsError, setBackupsError] = useState("");

  const [exporting, setExporting] = useState(false);

  const [file, setFile] = useState<File | null>(null);
  const [checking, setChecking] = useState(false);
  const [precheck, setPrecheck] = useState<ImportPrecheck | null>(null);
  const [precheckError, setPrecheckError] = useState("");
  const [confirmImportOpen, setConfirmImportOpen] = useState(false);

  const [restoreTarget, setRestoreTarget] = useState<BackupEntry | null>(null);

  const loadInfo = useCallback(async () => {
    setInfoLoading(true);
    setInfoError("");
    try {
      setInfo(await api.exportInfo());
    } catch (error) {
      setInfoError(error instanceof Error ? error.message : "数据概览读取失败，请重试。");
    } finally {
      setInfoLoading(false);
    }
  }, []);

  const loadBackups = useCallback(async () => {
    setBackupsLoading(true);
    setBackupsError("");
    try {
      const result = await api.listBackups();
      setBackups(result.backups);
    } catch (error) {
      setBackupsError(error instanceof Error ? error.message : "备份列表读取失败，请重试。");
      toast(error);
    } finally {
      setBackupsLoading(false);
    }
  }, [toast]);

  const loadAll = useCallback(() => {
    void loadInfo();
    void loadBackups();
  }, [loadInfo, loadBackups]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  async function exportAll() {
    if (exporting) return;
    setExporting(true);
    try {
      const { blob, filename } = await api.exportData();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = filename;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      toast(`已导出 ${filename}，浏览器已开始下载。`, "success");
      void loadBackups(); // 导出包同时进入备份列表
    } catch (error) {
      toast(error);
    } finally {
      setExporting(false);
    }
  }

  function onFileChange(event: ChangeEvent<HTMLInputElement>) {
    const chosen = event.target.files?.[0] ?? null;
    event.target.value = ""; // 允许再次选择同一文件
    setFile(chosen);
    setPrecheck(null);
    setPrecheckError("");
    if (!chosen) return;
    if (!chosen.name.toLowerCase().endsWith(".zip")) {
      setFile(null);
      setPrecheckError("请选择 .zip 格式的备份文件。");
      return;
    }
    setChecking(true);
    void api.importData(chosen, false)
      .then((result) => {
        if (isPrecheck(result)) setPrecheck(result);
        else setPrecheckError("该文件不是有效的导出包。");
      })
      .catch((error: unknown) => {
        setPrecheckError(error instanceof Error ? error.message : "备份包预检失败，请重试。");
      })
      .finally(() => setChecking(false));
  }

  /** 二次确认后执行导入；失败时 Toast + 弹窗内联展示后端中文错误。 */
  async function performImport() {
    if (!file) throw new Error("请先选择备份文件。");
    try {
      const result = await api.importData(file, true);
      const counts = result.counts;
      toast(`导入完成：${counts?.documents ?? 0} 份文档已恢复，原数据已自动备份。`, "success");
      setFile(null);
      setPrecheck(null);
      setPrecheckError("");
      void loadAll();
    } catch (error) {
      toast(error);
      throw error; // 保持确认框打开并显示错误
    }
  }

  /** 二次确认后执行备份恢复。 */
  async function performRestore() {
    if (!restoreTarget) throw new Error("未选择备份。");
    try {
      await api.restoreBackup(restoreTarget.name, true);
      toast(`已从备份「${restoreTarget.name}」恢复，原数据已自动备份。`, "success");
      setRestoreTarget(null);
      void loadAll();
    } catch (error) {
      toast(error);
      throw error;
    }
  }

  const exportDisabled = exporting || (info !== null && !info.can_export);

  return (
    <Card className="mb-6">
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="font-semibold">数据管理</h2>
            <Badge tone={siteScoped ? "warning" : "neutral"}>
              {siteScoped ? "全站站点数据" : "当前本机"}
            </Badge>
          </div>
          <p className="mt-1 text-[13px] leading-5 text-muted">
            {siteScoped
              ? "导出、导入与备份恢复作用于全站共享数据库与全站成员资料，导入/恢复将覆盖全站数据，请谨慎操作。"
              : "导出、导入与备份恢复；所有操作均在本机完成。"}
          </p>
        </div>
        <Button variant="secondary" busy={infoLoading || backupsLoading} onClick={loadAll}>刷新</Button>
      </div>

      {/* 1) 数据概览 */}
      {info && infoError && (
        <p role="alert" className="mt-4 text-sm text-negative">
          刷新失败，当前保留上次概览：{infoError}
        </p>
      )}
      {infoLoading && !info ? (
        <div className="mt-4"><Skeleton /></div>
      ) : info ? (
        <dl className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
          <OverviewTile label="文档" value={info.document_count} unit="份" />
          <OverviewTile label="学科" value={info.subject_count} unit="门" />
          <OverviewTile label="数据库大小" value={formatBytes(info.db_size)} />
          <OverviewTile label="上传文件大小" value={formatBytes(info.uploads_size)} />
        </dl>
      ) : (
        <p role="alert" className="mt-4 text-sm text-negative">
          {infoError || "数据概览读取失败，请点右上角「刷新」重试。"}
        </p>
      )}

      {/* 2) 导出全部数据 */}
      <div className="mt-5 rounded-row border border-line bg-surface p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="min-w-0 flex-1 basis-56">
            <p className="text-sm font-medium">导出全部数据</p>
            <p className="mt-1 text-[13px] leading-5 text-muted">
              打包文档、学科与学习记录为 zip；导出包不含 API Key、token 等密钥，可安全保存。
            </p>
          </div>
          <Button busy={exporting} disabled={exportDisabled} onClick={() => void exportAll()}>
            {exporting ? "正在打包…" : "导出全部数据"}
          </Button>
        </div>
        {exporting && (
          <p aria-live="polite" className="mt-2 text-[13px] text-muted">正在生成一致性备份包，请稍候…</p>
        )}
        {info && !info.can_export && !exporting && (
          <p className="mt-2 text-[13px] text-warning">另有导入或导出正在进行，请稍后再试。</p>
        )}
      </div>

      {/* 3) 从备份恢复 */}
      <div className="mt-4 rounded-row border border-line bg-surface p-4">
        <p className="text-sm font-medium">从备份恢复</p>
        <p className="mt-1 text-[13px] leading-5 text-muted">选择导出包（.zip），校验后确认覆盖当前数据；{BACKUP_HINT}。</p>
        <div className="mt-3 flex flex-wrap items-center gap-3">
          <label className="cursor-pointer">
            <span className="button-secondary inline-flex h-9 items-center justify-center gap-2 rounded-control px-4 text-sm font-medium">
              选择备份文件 (.zip)
            </span>
            <input
              type="file"
              accept=".zip,application/zip"
              className="sr-only"
              disabled={checking}
              onChange={onFileChange}
            />
          </label>
          {file && (
            <span className="min-w-0 truncate text-[13px] text-muted" title={file.name}>
              {file.name} · {formatBytes(file.size)}
            </span>
          )}
          {checking && <span aria-live="polite" className="text-[13px] text-muted">正在校验备份包…</span>}
        </div>
        {precheckError && <p role="alert" className="mt-3 break-words text-sm text-negative">{precheckError}</p>}
        {precheck && file && (
          <div className="mt-3 rounded-row border border-line bg-ground p-3">
            <p className="text-sm">
              包内版本 <span className="num font-medium">{precheck.app_version}</span>
              {precheck.exported_at && <span className="text-muted">（导出于 {formatTime(precheck.exported_at)}）</span>}
              ，将覆盖当前全部数据
            </p>
            <p className="mt-1 text-[13px] text-muted">
              {countsText(precheck.counts)} · 包大小 {formatBytes(precheck.package_size ?? file.size)}
            </p>
            <div className="mt-3 flex flex-wrap items-center gap-3">
              <Button variant="danger" onClick={() => setConfirmImportOpen(true)}>开始导入</Button>
              <span className="text-[13px] text-muted">{BACKUP_HINT}</span>
            </div>
          </div>
        )}
      </div>

      {/* 4) 备份列表 */}
      <div className="mt-5 border-t border-line pt-5">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h3 className="font-semibold">备份列表</h3>
          <span className="text-[13px] text-muted">{backups ? `共 ${backups.length} 个备份` : ""}</span>
        </div>
        <p className="mt-1 text-[13px] leading-5 text-muted">
          导出包与导入前自动备份都会列在这里；恢复前会自动备份当前数据。
        </p>
        <div className="mt-3">
          {backups && backupsError && (
            <p role="alert" className="mb-2 text-sm text-negative">
              刷新失败，当前保留上次备份列表：{backupsError}
            </p>
          )}
          {backupsLoading && !backups ? (
            <Skeleton />
          ) : backups === null ? (
            <p role="alert" className="text-sm text-negative">备份列表读取失败，请点右上角「刷新」重试。</p>
          ) : backups.length === 0 ? (
            <div className="rounded-row border border-dashed border-control px-4 py-8 text-center text-sm text-muted">
              暂无备份
            </div>
          ) : (
            <ul className="divide-y divide-line rounded-row border border-line bg-surface">
              {backups.map((entry) => (
                <BackupRow key={entry.name} entry={entry} onRestore={() => setRestoreTarget(entry)} />
              ))}
            </ul>
          )}
        </div>
      </div>

      {/* 危险操作二次确认 */}
      {confirmImportOpen && precheck && file && (
        <ConfirmActionDialog
          title="确认导入数据？"
          confirmLabel="确认导入"
          description={
            <>
              将用备份包「{file.name}」（{precheck.app_version}，{countsText(precheck.counts)}）覆盖{siteScoped ? "全站" : "当前"}全部数据。
              <br />
              {BACKUP_HINT}。
            </>
          }
          onConfirm={performImport}
          onClose={() => setConfirmImportOpen(false)}
        />
      )}
      {restoreTarget && (
        <ConfirmActionDialog
          title="确认恢复此备份？"
          confirmLabel="确认恢复"
          description={
            <>
              将从备份「{restoreTarget.name}」（{formatTime(restoreTarget.created_at)} · {formatBytes(restoreTarget.size)}
              {restoreTarget.app_version ? ` · ${restoreTarget.app_version}` : ""}）恢复，覆盖{siteScoped ? "全站" : "当前"}全部数据。
              <br />
              {BACKUP_HINT}。
            </>
          }
          onConfirm={performRestore}
          onClose={() => setRestoreTarget(null)}
        />
      )}
    </Card>
  );
}
