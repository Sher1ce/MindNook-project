// 共享类型：数据管理（导出 / 导入 / 备份恢复）域。统一由 ../types（barrel）对外导出，勿直接引用本文件。

/** GET /api/data/export/info 返回的数据概览。 */
export interface ExportInfo {
  db_size: number;
  uploads_size: number;
  document_count: number;
  subject_count: number;
  app_version: string;
  can_export: boolean;
  /** 契约外扩展字段，后端缺失时保持 undefined。 */
  schema_version?: number;
  busy?: boolean;
  backup_dir?: string;
  upload_file_count?: number;
  chunk_count?: number;
}

export type BackupKind = "export" | "import-backup" | "legacy" | "directory" | (string & {});

/** GET /api/data/backups 返回的单个备份条目。 */
export interface BackupEntry {
  name: string;
  /** 旧版 / 目录备份 restorable=false，前端禁用恢复按钮。 */
  restorable: boolean;
  size: number;
  created_at: string;
  kind?: BackupKind;
  path?: string;
  app_version?: string | null;
  schema_version?: number | null;
  database_size?: number;
  file_count?: number;
  counts?: { documents?: number; subjects?: number; chunks?: number } | null;
}

export interface BackupsResponse {
  backups: BackupEntry[];
  count?: number;
  backup_dir?: string;
}

export interface DataCounts {
  documents?: number;
  subjects?: number;
  chunks?: number;
  uploads_files?: number;
  uploads_bytes?: number;
  database_bytes?: number;
}

/** POST /api/data/import（confirm=false）预检返回：完整校验但不写数据。 */
export interface ImportPrecheck {
  confirmed: boolean;
  dry_run: true;
  valid: true;
  source?: string;
  app_version: string;
  schema_version: number;
  exported_at?: string;
  counts: DataCounts;
  file_count?: number;
  uploads_file_count?: number;
  package_size?: number;
  database_size?: number;
  would_backup?: boolean;
}

/** POST /api/data/import（confirm=true）与 restore 的成功返回。 */
export interface DataImportResult {
  app_version?: string | null;
  schema_version?: number;
  counts?: DataCounts | null;
  counts_match?: boolean;
  backup_dir?: string;
}
