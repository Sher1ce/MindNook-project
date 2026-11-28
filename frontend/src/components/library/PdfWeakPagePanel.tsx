import { useEffect, useState } from "react";
import { api } from "../../api/client";
import { Button } from "../Button";
import { Skeleton } from "../Skeleton";
import { useToast } from "../Toast";

interface PdfWeakPagePanelProps {
  documentId: string;
  hasWarnings: boolean;
  onRepaired: () => Promise<void> | void;
}

type RepairMode = "ocr" | "vision";

export function PdfWeakPagePanel({ documentId, hasWarnings, onRepaired }: PdfWeakPagePanelProps) {
  const toast = useToast();
  const [weakPages, setWeakPages] = useState<number[]>([]);
  const [warningOverride, setWarningOverride] = useState<boolean>();
  const [activePage, setActivePage] = useState<number | null>(null);
  const [imageUrl, setImageUrl] = useState("");
  const [imageError, setImageError] = useState("");
  const [imageRetry, setImageRetry] = useState(0);
  const [repairMode, setRepairMode] = useState<RepairMode | null>(null);

  useEffect(() => {
    let active = true;
    void api.documentWeakPages(documentId).then(({ weak_pages }) => {
      if (active) setWeakPages(weak_pages);
    }).catch(() => {});
    return () => { active = false; };
  }, [documentId]);

  useEffect(() => {
    if (activePage === null) return;
    let active = true;
    let url = "";
    void api.documentPageImageBlob(documentId, activePage).then((blob) => {
      if (!active) return;
      url = URL.createObjectURL(blob);
      setImageUrl(url);
    }).catch((cause) => {
      if (active) setImageError(cause instanceof Error ? cause.message : "加载 PDF 原图失败。");
    });
    return () => {
      active = false;
      if (url) URL.revokeObjectURL(url);
    };
  }, [documentId, activePage, imageRetry]);

  function selectPage(page: number) {
    if (page === activePage) return;
    setImageUrl("");
    setImageError("");
    setActivePage(page);
  }

  async function repair(mode: RepairMode) {
    if (activePage === null || repairMode !== null) return;
    setRepairMode(mode);
    try {
      const result = await api.repairWeakPages(documentId, {
        page_numbers: [activePage],
        use_vision: mode === "vision",
      });
      const message = result.repaired_pages.includes(activePage)
        ? `第 ${activePage} 页已补识`
        : `第 ${activePage} 页本次补识未改善正文`;
      toast(`${message}，剩余 ${result.remaining_weak_pages.length} 页弱页。`, "success");

      const refreshWeakPages = api.documentWeakPages(documentId).catch(() => ({
        weak_pages: result.remaining_weak_pages,
        warnings: result.warnings,
      }));
      const refreshPreview = Promise.resolve().then(onRepaired).catch(() => {
        toast("已完成补识，资料列表刷新失败，请重试刷新。");
      });
      const { weak_pages, warnings } = await refreshWeakPages;
      setWeakPages(weak_pages);
      setWarningOverride(warnings.length > 0);
      if (!weak_pages.includes(activePage)) setActivePage(null);
      await refreshPreview;
    } catch (cause) {
      toast(cause);
    } finally {
      setRepairMode(null);
    }
  }

  if (!weakPages.length && !(warningOverride ?? hasWarnings)) return null;

  return (
    <details className="mb-4 rounded-panel border border-line bg-surface/40">
      <summary className="cursor-pointer rounded-panel px-3 py-2.5 text-sm font-medium text-text">
        PDF 弱页原图对照
        <span className="ml-2 font-normal text-muted">
          {weakPages.length ? `共 ${weakPages.length} 页` : "有解析警告"}
        </span>
      </summary>
      <div className="space-y-3 border-t border-line px-3 py-3">
        {weakPages.length ? (
          <>
            <div role="group" aria-label="选择弱页" className="flex flex-wrap gap-2">
              {weakPages.slice(0, 12).map((page) => (
                <Button
                  key={page}
                  variant="secondary"
                  className="!px-3 aria-pressed:border-accent aria-pressed:text-accent"
                  aria-pressed={activePage === page}
                  disabled={repairMode !== null}
                  onClick={() => selectPage(page)}
                >
                  第 {page} 页
                </Button>
              ))}
            </div>
            {weakPages.length > 12 && <p className="text-[13px] text-muted">当前显示前 12 页。</p>}
          </>
        ) : <p className="text-sm text-muted">暂无可选弱页。</p>}

        {activePage !== null && (
          <div className="space-y-3">
            {imageError ? (
              <div className="flex flex-wrap items-center gap-2">
                <p role="alert" className="text-sm text-negative">{imageError}</p>
                <Button variant="secondary" onClick={() => {
                  setImageError("");
                  setImageRetry((attempt) => attempt + 1);
                }}>重试</Button>
              </div>
            ) : imageUrl ? (
              <figure className="space-y-2">
                <img src={imageUrl} alt={`PDF 第 ${activePage} 页原图`} className="block h-auto w-full rounded-row border border-line" />
                <figcaption>
                  <a href={imageUrl} target="_blank" rel="noopener noreferrer" className="text-sm text-accent underline underline-offset-2">
                    在新标签页查看原图
                  </a>
                </figcaption>
              </figure>
            ) : <Skeleton rows={2} rowClassName="h-5" label={`加载第 ${activePage} 页原图中…`} />}
            <div className="flex flex-wrap gap-2">
              <Button busy={repairMode === "ocr"} disabled={repairMode !== null} onClick={() => void repair("ocr")}>
                本地 OCR 补识本页
              </Button>
              <Button
                variant="secondary"
                busy={repairMode === "vision"}
                disabled={repairMode !== null}
                aria-describedby="pdf-weak-page-vision-note"
                onClick={() => void repair("vision")}
              >
                视觉模型精识公式
              </Button>
            </div>
            <p id="pdf-weak-page-vision-note" className="text-[13px] text-muted">
              将发送当前页图片至已配置的视觉模型识别复杂公式。
            </p>
          </div>
        )}
      </div>
    </details>
  );
}
