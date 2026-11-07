import { PageHeader } from "../components/PageHeader";
import { useCallback, useEffect, useRef, useState } from "react";
import { Plus, Send, Trash2, Save } from "lucide-react";
import { api } from "../api/client";
import type { ChatMessage, ChatSession, Document, WebSearchMode } from "../api/types";
import { Button } from "../components/Button";
import { Skeleton } from "../components/Skeleton";
import { Spinner } from "../components/Spinner";
import { EmptyState } from "../components/EmptyState";
import { DocumentSelect } from "../components/DocumentSelect";
import { MarkdownAnswer } from "../components/MarkdownAnswer";
import { useToast } from "../components/Toast";
import { WebSources, webSearchStatus } from "../components/WebSources";
export function ChatPage() {
  const toast = useToast();
  const [sessions, setSessions] = useState<ChatSession[]>([]);
  const [current, setCurrent] = useState<ChatSession | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [documents, setDocuments] = useState<Document[]>([]);
  const [scope, setScope] = useState<string[]>([]);
  const [webSearch, setWebSearch] = useState<WebSearchMode>(() => {
    try {
      return localStorage.getItem("chat_web_search") === "fallback" ? "fallback" : "off";
    } catch {
      return "off";
    }
  });
  const requestModes = useRef<Record<string, WebSearchMode>>({});
  const [title, setTitle] = useState("");
  const [draft, setDraft] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [sending, setSending] = useState(false);
  const [messageLoading, setMessageLoading] = useState(false);
  const [messageError, setMessageError] = useState(false);
  const [initError, setInitError] = useState(false);
  const bottom = useRef<HTMLDivElement>(null);
  const textarea = useRef<HTMLTextAreaElement>(null);
  const switching = useRef(0);
  function changeWebSearch() {
    const next = webSearch === "off" ? "fallback" : "off";
    setWebSearch(next);
    try {
      localStorage.setItem("chat_web_search", next);
    } catch {
      // Storage may be unavailable; keep the current page usable.
    }
  }
  function documentImported(document: Document) {
    setDocuments((old) => [document, ...old.filter((item) => item.id !== document.id)]);
  }
  const choose = useCallback(
    async (session: ChatSession) => {
      const sequence = ++switching.current;
      setCurrent(session);
      setTitle(session.title);
      setScope(session.document_ids);
      setMessages([]);
      setMessageLoading(true);
      setMessageError(false);
      try {
        const data = await api.messages(session.id);
        if (sequence === switching.current) setMessages(data);
      } catch (error) {
        if (sequence === switching.current) {
          toast(error);
          setMessageError(true);
        }
      } finally {
        if (sequence === switching.current) setMessageLoading(false);
      }
    },
    [toast],
  );
  const initialize = useCallback(async () => {
    setLoading(true);
    setInitError(false);
    try {
      const data = await api.sessions();
      const list = data.length ? data : [await api.createSession()];
      setSessions(list);
      await choose(list[0]);
    } catch (error) {
      toast(error);
      setInitError(true);
    } finally {
      setLoading(false);
    }
  }, [choose, toast]);
  useEffect(() => {
    void initialize();
    api.documents().then(setDocuments).catch(toast);
  }, [initialize, toast]);
  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, sending]);
  useEffect(() => {
    const input = textarea.current;
    if (input) {
      input.style.height = "auto";
      input.style.height = `${Math.min(input.scrollHeight, 220)}px`;
    }
  }, [draft]);
  async function create() {
    setBusy(true);
    try {
      const session = await api.createSession(scope);
      setSessions((s) => [session, ...s]);
      await choose(session);
    } catch (error) {
      toast(error);
    } finally {
      setBusy(false);
    }
  }
  async function rename() {
    if (!current || !title.trim()) return;
    setBusy(true);
    try {
      const session = await api.renameSession(current.id, title.trim());
      setCurrent(session);
      setSessions((list) => list.map((s) => (s.id === session.id ? session : s)));
    } catch (error) {
      toast(error);
    } finally {
      setBusy(false);
    }
  }
  async function remove(session: ChatSession) {
    if (!window.confirm(`确定删除会话“${session.title}”？`)) return;
    setBusy(true);
    try {
      await api.deleteSession(session.id);
      const list = sessions.filter((s) => s.id !== session.id);
      setSessions(list);
      if (current?.id === session.id) {
        if (list.length) await choose(list[0]);
        else {
          const fresh = await api.createSession();
          setSessions([fresh]);
          await choose(fresh);
        }
      }
    } catch (error) {
      toast(error);
    } finally {
      setBusy(false);
    }
  }
  async function send() {
    if (!current || !draft.trim() || sending || busy || messageLoading || messageError) return;
    setSending(true);
    const content = draft.trim();
    const mode = webSearch;
    try {
      const result = await api.send(current.id, content, scope, mode);
      requestModes.current[result.assistant_message.id] = mode;
      setMessages((old) => [...old, result.user_message, result.assistant_message]);
      setDraft("");
      setSessions((old) => old.map((s) => (s.id === current.id ? { ...s, message_count: s.message_count + 2 } : s)));
    } catch (error) {
      toast(error);
    } finally {
      setSending(false);
      textarea.current?.focus();
    }
  }
  const locked = busy || sending || loading;
  return (
    <>
      <PageHeader title="对话" description="围绕资料提问，让每个答案有据可查" />
      <div className="flex min-h-[650px] flex-col md:flex-row overflow-hidden rounded-panel border border-line bg-white ">
        <aside className="w-full shrink-0 border-b border-line bg-white p-3 md:w-60 md:border-b-0 md:border-r">
          <Button variant="secondary" className="mb-4 w-full" disabled={locked} onClick={() => void create()}>
            <Plus size={16} />
            新建会话
          </Button>
          {loading ? (
            <Skeleton rowClassName="h-12" />
          ) : initError ? (
            <EmptyState title="会话加载失败" action={<Button variant="secondary" onClick={() => void initialize()}>重试</Button>} />
          ) : (
            <div className="stagger-list max-h-48 space-y-2 overflow-y-auto md:max-h-[70vh]">
              {sessions.map((session) => (
                <div
                  key={session.id}
                  className={`flex items-center rounded-lg ${current?.id === session.id ? "bg-[#efefed] text-text" : "hover:bg-surface"}`}
                >
                  <button
                    disabled={locked || messageLoading}
                    onClick={() => void choose(session)}
                    className="transition-[transform,background-color,border-color,color,opacity] duration-150 ease-out active:scale-[0.98] disabled:active:scale-100 min-w-0 flex-1 truncate p-3 text-left text-sm"
                  >
                    {session.title}
                  </button>
                  <button
                    disabled={locked}
                    aria-label={`删除会话 ${session.title}`}
                    className="transition-[transform,background-color,border-color,color,opacity] duration-150 ease-out active:scale-[0.98] disabled:active:scale-100 mr-2 p-1 text-muted hover:text-negative disabled:opacity-40"
                    onClick={() => void remove(session)}
                  >
                    <Trash2 size={14} />
                  </button>
                </div>
              ))}
            </div>
          )}
        </aside>
        <section className="flex min-w-0 flex-1 flex-col">
          {current && (
            <>
              <div className="space-y-3 border-b border-line p-4">
                <div className="flex gap-2">
                  <input
                    aria-label="会话标题"
                    className="min-w-0 flex-1 font-medium"
                    value={title}
                    disabled={locked}
                    onChange={(e) => setTitle(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") void rename();
                    }}
                  />
                  <Button
                    variant="secondary"
                    disabled={locked || !title.trim() || title.trim() === current.title}
                    onClick={() => void rename()}
                  >
                    <Save size={15} />
                    保存标题
                  </Button>
                </div>
                <details>
                  <summary className="num cursor-pointer text-sm text-muted">
                    资料范围：{scope.length ? `已选 ${scope.length} 份` : "全库"}
                  </summary>
                  <div className="pt-2">
                    <DocumentSelect documents={documents} value={scope} onChange={setScope} disabled={locked} />
                  </div>
                </details>
                <div className="flex items-center gap-2 text-sm" title="开启后，仅当你的资料里没有相关内容时才联网搜索（每次最多 1 次）">
                  <span id="chat-web-search-label">联网补充</span>
                  <button
                    type="button"
                    role="switch"
                    aria-checked={webSearch === "fallback"}
                    aria-labelledby="chat-web-search-label"
                    disabled={locked}
                    onClick={changeWebSearch}
                    className={`rounded-lg px-3 py-2 font-medium disabled:cursor-not-allowed disabled:opacity-50 ${webSearch === "fallback" ? "bg-surface text-accent" : "bg-surface text-muted"}`}
                  >
                    {webSearch === "fallback" ? "兜底" : "关"}
                  </button>
                </div>
              </div>
              <div className="max-h-[60vh] min-h-64 flex-1 space-y-5 overflow-y-auto p-5">
                {messageLoading ? (
                  <Skeleton rowClassName="h-24" />
                ) : messageError ? (
                  <EmptyState title="消息加载失败" action={<Button variant="secondary" onClick={() => void choose(current)}>重试</Button>} />
                ) : !messages.length ? (
                  <EmptyState
                    title="开始一段学习对话"
                    description="例如：这份资料的核心概念是什么？"
                    action={
                      <Button
                        variant="secondary"
                        onClick={() => {
                          setDraft("请总结资料中的核心概念");
                          textarea.current?.focus();
                        }}
                      >
                        试试这个问题
                      </Button>
                    }
                  />
                ) : (
                  messages.map((message) => (
                    <div key={message.id} className={`flex ${message.role === "user" ? "justify-end" : "justify-start"}`}>
                      <div
                        className={`max-w-[95%] ${message.role === "user" ? "rounded-panel bg-canvas px-4 py-3" : "w-full bg-white py-3"}`}
                      >
                        <p className="mb-2 text-[13px] text-muted">{message.role === "user" ? "你" : "AI-learner"}</p>
                        {message.role === "assistant" ? (
                          <>
                            <MarkdownAnswer content={message.content} citations={message.citations} />
                            {webSearch === "fallback" && (
                              <>
                                <WebSources citations={message.web_citations} onImported={documentImported} />
                                {requestModes.current[message.id] !== "off" && webSearchStatus(message) && (
                                  <p className="mt-3 text-[13px] text-muted">{webSearchStatus(message)}</p>
                                )}
                              </>
                            )}
                          </>
                        ) : (
                          <p className="whitespace-pre-wrap break-words text-sm">{message.content}</p>
                        )}
                      </div>
                    </div>
                  ))
                )}
                {sending && (
                  <p role="status" className="text-sm text-muted">
                    <Spinner /> 思考中…
                  </p>
                )}
                <div ref={bottom} />
              </div>
              <div className="border-t border-line p-4">
                <textarea
                  ref={textarea}
                  aria-label="输入问题"
                  className="max-h-56 min-h-20 w-full resize-none border-control bg-white"
                  value={draft}
                  disabled={locked || messageLoading || messageError}
                  placeholder="输入问题，Enter 发送，Shift+Enter 换行"
                  onChange={(e) => setDraft(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                      e.preventDefault();
                      void send();
                    }
                  }}
                />
                <div className="mt-2 flex flex-wrap items-center justify-end gap-2">
                  {webSearch === "fallback" && <p className="text-[13px] text-muted">本地无结果时会联网</p>}
                  <Button busy={sending} disabled={locked || messageLoading || messageError || !draft.trim()} onClick={() => void send()}>
                    <Send size={16} />
                    {sending ? "思考中…" : "发送"}
                  </Button>
                </div>
              </div>
            </>
          )}
        </section>
      </div>
    </>
  );
}
