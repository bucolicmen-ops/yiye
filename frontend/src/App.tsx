import { FormEvent, useEffect, useRef, useState } from "react";
import {
  Config,
  Message,
  Project,
  ProjectSummary,
  Version,
  bootstrap,
  createProject,
  deleteProject,
  downloadUrl,
  generateProject,
  getProject,
  iterateProject,
  listProjects,
  renameProject,
  selectVersion,
  shareUrl,
} from "./api";
import { Composer } from "./components/Composer";
import { Frame } from "./components/Frame";
import { GlyphBadge } from "./components/GlyphBadge";
import { MessageView, PendingSteps } from "./components/MessageView";
import { ProjectMenu } from "./components/ProjectMenu";
import { VersionCard } from "./components/VersionCard";
import { repairProjectMessages } from "./repairMessages";

const EXAMPLES = [
  {
    label: "项目看板",
    prompt: "我要一个带优先级、截止日、拖拽排序的项目看板",
  },
  {
    label: "个人主页",
    prompt: "给一位全栈工程师做个人主页，技能有 React、TypeScript 和 FastAPI",
  },
  {
    label: "房贷月供",
    prompt: "一个能算房贷月供的计算器，带提前还款对比",
  },
];

const STATUS: Record<string, string> = {
  draft: "草稿",
  generating: "生成中",
  ready: "可用",
  failed: "失败",
};

const OPEN_KEY = "yiye_open_project";
const NARROW_QUERY = "(max-width: 960px)";

function formatRelativeTime(value: string): string {
  const stamp = Date.parse(value);
  if (!Number.isFinite(stamp)) return "";
  const minutes = Math.max(0, Math.floor((Date.now() - stamp) / 60000));
  if (minutes < 1) return "刚刚";
  if (minutes < 60) return minutes + " 分钟前";
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return hours + " 小时前";
  const days = Math.floor(hours / 24);
  if (days < 30) return days + " 天前";
  return new Date(stamp).toLocaleDateString("zh-CN", { month: "numeric", day: "numeric" });
}

function focusVersion(project: Project): string | null {
  return project.active_version_id || project.versions[project.versions.length - 1]?.id || null;
}

function projectIdFromUrl(): string | null {
  return new URLSearchParams(window.location.search).get("p");
}

function versionIdFromUrl(): string | null {
  return new URLSearchParams(window.location.search).get("v");
}

function writeProjectUrl(
  id: string | null,
  versionId: string | null = null,
  mode: "push" | "replace" = "replace",
) {
  const url = new URL(window.location.href);
  if (id) url.searchParams.set("p", id);
  else url.searchParams.delete("p");
  if (id && versionId) url.searchParams.set("v", versionId);
  else url.searchParams.delete("v");
  const next = url.pathname + url.search + url.hash;
  const current = window.location.pathname + window.location.search + window.location.hash;
  if (next === current) return;
  if (mode === "push") window.history.pushState({ p: id, v: versionId }, "", next);
  else window.history.replaceState({ p: id, v: versionId }, "", next);
}

type ThreadItem =
  | { kind: "message"; id: string; message: Message }
  | { kind: "version"; id: string; version: Version };

function threadOf(project: Project): ThreadItem[] {
  const rows: ThreadItem[] = project.messages.map((message) => ({
    kind: "message",
    id: message.id,
    message,
  }));
  for (const version of project.versions) {
    let insertAt = rows.length;
    for (let index = 0; index < rows.length; index += 1) {
      const row = rows[index];
      if (row.kind !== "message") continue;
      const message = row.message;
      const fromUser = message.author === "user" || message.role === "user";
      if (fromUser || message.kind === "brief") continue;
      // Place cards above the following Alex reply so ThinkPanel cannot bury them
      if (message.created_at >= version.created_at) {
        insertAt = index;
        break;
      }
    }
    // Keep race siblings in creation order: 版本1 above 版本2
    while (insertAt < rows.length && rows[insertAt].kind === "version") {
      const existing = rows[insertAt];
      if (existing.kind !== "version") break;
      if (existing.version.created_at > version.created_at) break;
      insertAt += 1;
    }
    rows.splice(insertAt, 0, { kind: "version", id: version.id, version });
  }
  return rows;
}

export function App() {
  const [config, setConfig] = useState<Config | null>(null);
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [current, setCurrent] = useState<Project | null>(null);
  const [prompt, setPrompt] = useState("");
  const [instruction, setInstruction] = useState("");
  const [busy, setBusy] = useState(false);
  const [busyLabel, setBusyLabel] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [copiedToken, setCopiedToken] = useState<string | null>(null);
  const [viewingId, setViewingId] = useState<string | null>(null);
  const [previewOpen, setPreviewOpen] = useState(() => !!versionIdFromUrl());
  const [narrow, setNarrow] = useState(() =>
    typeof window !== "undefined" ? window.matchMedia(NARROW_QUERY).matches : false,
  );
  const [menuId, setMenuId] = useState<string | null>(null);
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [renameDraft, setRenameDraft] = useState("");
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [ready, setReady] = useState(false);
  const [opening, setOpening] = useState(false);
  const [bootViewing] = useState(() => !!(projectIdFromUrl() || sessionStorage.getItem(OPEN_KEY)));
  const chatEndRef = useRef<HTMLDivElement>(null);
  const scrollToEndAfterBusy = useRef(false);
  const navSeq = useRef(0);
  const currentRef = useRef<Project | null>(null);
  const narrowRef = useRef(narrow);
  currentRef.current = current;
  narrowRef.current = narrow;

  useEffect(() => {
    const media = window.matchMedia(NARROW_QUERY);
    const sync = () => setNarrow(media.matches);
    sync();
    media.addEventListener("change", sync);
    return () => media.removeEventListener("change", sync);
  }, []);

  useEffect(() => {
    const onPopState = () => {
      const projectId = projectIdFromUrl();
      const versionId = versionIdFromUrl();
      if (!projectId) {
        navSeq.current += 1;
        setOpening(false);
        setCurrent(null);
        setViewingId(null);
        setPreviewOpen(false);
        setError(null);
        sessionStorage.removeItem(OPEN_KEY);
        return;
      }
      const opened = currentRef.current;
      if (opened && opened.id === projectId) {
        if (versionId && opened.versions.some((item) => item.id === versionId)) {
          setViewingId(versionId);
          setPreviewOpen(narrowRef.current);
        } else {
          setPreviewOpen(false);
        }
        return;
      }
      const seq = ++navSeq.current;
      setOpening(true);
      setPreviewOpen(false);
      sessionStorage.setItem(OPEN_KEY, projectId);
      void (async () => {
        try {
          const project = await getProject(projectId);
          if (seq !== navSeq.current) return;
          const previewId =
            versionId && project.versions.some((item) => item.id === versionId)
              ? versionId
              : focusVersion(project);
          showProject(project, {
            previewVersionId: previewId,
            openPreview: !!versionId && narrowRef.current,
            history: "replace",
          });
        } catch (err) {
          if (seq !== navSeq.current) return;
          sessionStorage.removeItem(OPEN_KEY);
          writeProjectUrl(null, null, "replace");
          setError(err instanceof Error ? err.message : "这一页没有打开");
          setCurrent(null);
          setViewingId(null);
          setPreviewOpen(false);
        } finally {
          if (seq === navSeq.current) setOpening(false);
        }
      })();
    };
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  useEffect(() => {
    if (!busy) return;
    chatEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [busy, busyLabel]);

  useEffect(() => {
    if (!current || !viewingId || busy) return;
    if (scrollToEndAfterBusy.current) {
      scrollToEndAfterBusy.current = false;
      const versions = current.versions;
      const latest = versions[versions.length - 1];
      const batchId = latest?.batch_id;
      const firstOfBatch =
        (batchId ? versions.find((item) => item.batch_id === batchId) : null) || latest;
      const targetId = firstOfBatch?.id || viewingId;
      const node = document.getElementById("thread-version-" + targetId);
      const frame = window.requestAnimationFrame(() => {
        if (node) node.scrollIntoView({ behavior: "smooth", block: "start" });
        else chatEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
      });
      return () => window.cancelAnimationFrame(frame);
    }
    const node = document.getElementById("thread-version-" + viewingId);
    if (!node) return;
    const frame = window.requestAnimationFrame(() => {
      // nearest keeps sibling race cards in view on the narrow desktop chat column
      node.scrollIntoView({ behavior: "smooth", block: "nearest" });
    });
    return () => window.cancelAnimationFrame(frame);
  }, [current?.id, viewingId, busy]);

  function showProject(
    project: Project,
    options?: {
      previewVersionId?: string | null;
      openPreview?: boolean;
      history?: "push" | "replace";
    },
  ) {
    const nextView = options?.previewVersionId || focusVersion(project);
    const historyMode = options?.history || "replace";
    setCurrent(repairProjectMessages(project));
    setViewingId(nextView);
    sessionStorage.setItem(OPEN_KEY, project.id);
    const shouldPreview = options?.openPreview ?? (narrow && !!versionIdFromUrl());
    if (shouldPreview && nextView) {
      setPreviewOpen(true);
      writeProjectUrl(project.id, nextView, historyMode);
    } else {
      setPreviewOpen(false);
      writeProjectUrl(project.id, null, historyMode);
    }
  }

  function showDashboard(historyMode: "push" | "replace" = "push") {
    navSeq.current += 1;
    setOpening(false);
    setCurrent(null);
    setViewingId(null);
    setPreviewOpen(false);
    setError(null);
    sessionStorage.removeItem(OPEN_KEY);
    writeProjectUrl(null, null, historyMode);
  }

  function closeMobilePreview() {
    if (!current) return;
    // Prefer history.back so the system swipe-back gesture matches the button.
    if (versionIdFromUrl()) {
      window.history.back();
      return;
    }
    setPreviewOpen(false);
    writeProjectUrl(current.id, null, "replace");
  }

  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        const saved = projectIdFromUrl() || sessionStorage.getItem(OPEN_KEY);
        const savedVersion = versionIdFromUrl();
        const boot = await bootstrap(saved);
        if (!alive) return;
        setConfig(boot.config);
        setProjects(boot.projects);
        if (saved && boot.project) {
          const opened = boot.project;
          const previewId =
            savedVersion && opened.versions.some((item) => item.id === savedVersion)
              ? savedVersion
              : focusVersion(opened);
          showProject(opened, {
            previewVersionId: previewId,
            openPreview: !!savedVersion && window.matchMedia(NARROW_QUERY).matches,
          });
        } else if (saved) {
          sessionStorage.removeItem(OPEN_KEY);
          writeProjectUrl(null, null);
        }
      } catch (err) {
        if (alive) setError(err instanceof Error ? err.message : "页面没有打开");
      } finally {
        if (alive) setReady(true);
      }
    })();
    return () => {
      alive = false;
    };
  }, []);

  useEffect(() => {
    if (!narrow) {
      setPreviewOpen(false);
      const projectId = projectIdFromUrl();
      if (projectId && versionIdFromUrl()) writeProjectUrl(projectId, null, "replace");
    }
  }, [narrow]);

  useEffect(() => {
    const active = narrow && previewOpen && !!current && !!viewingId;
    if (!active) {
      document.body.classList.remove("is-mobile-previewing");
      document.documentElement.style.removeProperty("--app-height");
      document.documentElement.style.removeProperty("--app-offset-top");
      return;
    }
    document.body.classList.add("is-mobile-previewing");
    const syncHeight = () => {
      const viewport = window.visualViewport;
      const height = Math.round(viewport?.height || window.innerHeight);
      document.documentElement.style.setProperty("--app-height", height + "px");
      // iOS Chrome shifts the layout viewport when the URL bar collapses.
      if (viewport) {
        document.documentElement.style.setProperty(
          "--app-offset-top",
          Math.round(viewport.offsetTop) + "px",
        );
      }
    };
    syncHeight();
    window.visualViewport?.addEventListener("resize", syncHeight);
    window.visualViewport?.addEventListener("scroll", syncHeight);
    window.addEventListener("resize", syncHeight);
    return () => {
      document.body.classList.remove("is-mobile-previewing");
      document.documentElement.style.removeProperty("--app-height");
      document.documentElement.style.removeProperty("--app-offset-top");
      window.visualViewport?.removeEventListener("resize", syncHeight);
      window.visualViewport?.removeEventListener("scroll", syncHeight);
      window.removeEventListener("resize", syncHeight);
    };
  }, [narrow, previewOpen, current, viewingId]);

  async function refreshList() {
    setProjects(await listProjects());
  }

  async function openProject(id: string) {
    if (opening || busy) return;
    const seq = ++navSeq.current;
    setError(null);
    setOpening(true);
    setCurrent(null);
    setViewingId(null);
    setPreviewOpen(false);
    sessionStorage.setItem(OPEN_KEY, id);
    writeProjectUrl(id, null, "push");
    try {
      const opened = await getProject(id);
      if (seq !== navSeq.current) return;
      showProject(opened, { openPreview: false, history: "replace" });
    } catch (err) {
      if (seq !== navSeq.current) return;
      setOpening(false);
      sessionStorage.removeItem(OPEN_KEY);
      writeProjectUrl(null, null, "replace");
      setError(err instanceof Error ? err.message : "这一页没有打开");
      return;
    }
    if (seq !== navSeq.current) return;
    setOpening(false);
  }

  async function onCreate(event: FormEvent) {
    event.preventDefault();
    event.stopPropagation();
    const text = prompt.trim();
    if (!text || busy || opening) return;
    const seq = ++navSeq.current;
    const now = new Date().toISOString();
    // Drop any stale console identity before entering a brand-new project.
    sessionStorage.removeItem(OPEN_KEY);
    setPreviewOpen(false);
    setViewingId(null);
    setInstruction("");
    setError(null);
    setPrompt("");
    setOpening(false);
    setBusy(true);
    setBusyLabel("正在写这一页，通常要一会儿。");
    setCurrent({
      id: "pending-create",
      title: text.length > 20 ? text.slice(0, 20) + "…" : text,
      prompt: text,
      status: "draft",
      active_version_id: null,
      error: null,
      created_at: now,
      updated_at: now,
      messages: [
        {
          id: "local-user-pending",
          role: "user",
          author: "user",
          kind: "text",
          content: text,
          payload: null,
          created_at: now,
        },
      ],
      versions: [],
    });
    let createdId = "";
    try {
      const created = await createProject(text);
      if (seq !== navSeq.current) return;
      createdId = created.id;
      showProject(created, { openPreview: false, history: "push" });
      void refreshList();
      const done = await generateProject(created.id);
      if (seq !== navSeq.current) return;
      scrollToEndAfterBusy.current = true;
      showProject(done, { openPreview: false, history: "replace" });
      await refreshList();
    } catch (err) {
      if (seq !== navSeq.current) return;
      setError(err instanceof Error ? err.message : "生成失败");
      try {
        if (createdId) showProject(await getProject(createdId), { openPreview: false, history: "replace" });
        else showDashboard("replace");
        await refreshList();
      } catch {
        if (!createdId) showDashboard("replace");
      }
    } finally {
      if (seq === navSeq.current) {
        setBusy(false);
        setBusyLabel("");
      }
    }
  }

  async function onOpenPreview(versionId: string) {
    if (!current || busy) return;
    const projectId = current.id;
    setError(null);
    setViewingId(versionId);
    if (narrow) {
      const historyMode = previewOpen ? "replace" : "push";
      setPreviewOpen(true);
      writeProjectUrl(projectId, versionId, historyMode);
    } else {
      setPreviewOpen(false);
      writeProjectUrl(projectId, null, "replace");
    }
    try {
      const next = await selectVersion(projectId, versionId);
      setCurrent(repairProjectMessages(next));
      setViewingId(versionId);
      await refreshList();
    } catch (err) {
      setError(err instanceof Error ? err.message : "打开预览失败");
      if (narrow) {
        setPreviewOpen(false);
        writeProjectUrl(projectId, null, "replace");
      }
    }
  }

  async function onIterate(event: FormEvent) {
    event.preventDefault();
    if (!current || busy) return;
    const text = instruction.trim();
    if (!text) return;
    const snapshot = current;
    const optimistic: Message = {
      id: "local-user-" + Date.now(),
      role: "user",
      author: "user",
      kind: "text",
      content: text,
      payload: null,
      created_at: new Date().toISOString(),
    };
    setCurrent({ ...current, messages: [...current.messages, optimistic] });
    setInstruction("");
    setBusy(true);
    setBusyLabel("正在按修改意见重做这一页。");
    setError(null);
    try {
      const done = await iterateProject(current.id, text);
      scrollToEndAfterBusy.current = true;
      showProject(done, { openPreview: false });
      await refreshList();
    } catch (err) {
      setCurrent(repairProjectMessages(snapshot));
      setInstruction(text);
      setError(err instanceof Error ? err.message : "修改失败");
    } finally {
      setBusy(false);
      setBusyLabel("");
    }
  }

  async function onCopyShare(token: string) {
    try {
      await navigator.clipboard.writeText(shareUrl(token));
      setCopiedToken(token);
    } catch {
      setCopiedToken(null);
      setError("没有复制成功，可以打开分享页，从地址栏复制。");
    }
  }

  function startRename(item: ProjectSummary) {
    setMenuId(null);
    setRenamingId(item.id);
    setRenameDraft(item.title);
  }

  async function saveRename(id: string) {
    const title = renameDraft.trim();
    if (!title) {
      setError("先写一个标题");
      return;
    }
    setError(null);
    try {
      await renameProject(id, title);
      setRenamingId(null);
      setRenameDraft("");
      await refreshList();
    } catch (err) {
      setError(err instanceof Error ? err.message : "重命名失败");
    }
  }

  async function onDeleteProject(id: string) {
    setMenuId(null);
    if (deletingId || busy || opening) return;
    if (!window.confirm("删除这一页？版本也会一起去掉。")) return;
    setError(null);
    setDeletingId(id);
    try {
      await deleteProject(id);
      if (sessionStorage.getItem(OPEN_KEY) === id || projectIdFromUrl() === id) {
        sessionStorage.removeItem(OPEN_KEY);
        writeProjectUrl(null, null);
        setCurrent(null);
        setViewingId(null);
        setPreviewOpen(false);
      }
      setProjects((prev) => prev.filter((item) => item.id !== id));
      await refreshList();
    } catch (err) {
      setError(err instanceof Error ? err.message : "删除失败");
    } finally {
      setDeletingId(null);
    }
  }

  const viewing = current?.versions.find((item) => item.id === viewingId) || null;
  const thread = current ? threadOf(current) : [];
  const modeLabel = !config
    ? error
      ? "未连接"
      : "连接中…"
    : config.llm_configured
      ? config.model || "已配置模型"
      : "示例模式";
  const showBootLoading = !ready && !error;
  const showOpenLoading = opening || (!ready && bootViewing);
  const shellViewing = !!current || showOpenLoading;
  const mobilePreview = narrow && previewOpen && !!current && !!viewing;

  return (
    <div
      className={[
        shellViewing ? "shell viewing" : "shell",
        narrow ? "narrow" : "",
        mobilePreview ? "mobile-previewing" : "",
      ]
        .filter(Boolean)
        .join(" ")}
      aria-busy={!ready || opening}
    >
      {!mobilePreview && (
        <header className="top">
          <button type="button" className="brand" onClick={() => showDashboard()} disabled={!ready}>
            <GlyphBadge className="mark" size={32} fontSize={15} dy={1.2}>
              页
            </GlyphBadge>
            <div>
              <strong>一页</strong>
              <p>工作台</p>
            </div>
          </button>
          <span className={config?.llm_configured ? "pill on" : "pill"}>{modeLabel}</span>
        </header>
      )}
      {showOpenLoading && (
        <main className="workspace chat-only" aria-busy="true">
          <section className="chat" aria-label="对话">
            <div className="chat-scroll">
              <div className="boot-loading">
                <span className="boot-spinner" aria-hidden="true" />
                正在打开工作台…
              </div>
            </div>
          </section>
          <section className="preview desktop-preview" aria-label="页面预览">
            <div className="empty-preview">
              <div className="boot-loading">
                <span className="boot-spinner" aria-hidden="true" />
                加载预览…
              </div>
            </div>
          </section>
        </main>
      )}
      {showBootLoading && !showOpenLoading && (
        <main className="dashboard" aria-busy="true">
          <div className="dash-wrap">
            <div className="boot-loading" style={{ padding: "48px 0" }}>
              <span className="boot-spinner" aria-hidden="true" />
              正在打开工作台…
            </div>
          </div>
        </main>
      )}
      {ready && !current && !opening && (
        <main className="dashboard" aria-busy={busy}>
          <p className="sr" aria-live="polite">
            {busy ? "正在生成，请稍等。" : error || ""}
          </p>
          {error && (
            <p className="banner" role="alert">
              {error}
              <button
                type="button"
                className="banner-retry"
                onClick={() => window.location.reload()}
                style={{ marginLeft: 12 }}
              >
                再试一次
              </button>
            </p>
          )}
          <div className="dash-wrap">
            <form
              className="hero"
              onSubmit={onCreate}
              onKeyDown={(event) => {
                if (event.key === "Enter" && (event.target as HTMLElement).tagName !== "TEXTAREA") {
                  event.preventDefault();
                }
              }}
            >
              <h1>工作台</h1>
              <p>写一句话，先并行写出两个版本并打分择优。之后每改一次，对话里再多一个版本。</p>
              <p className="hint">写给谁、要完成什么、有什么偏好，一句话就够。</p>
              <div className={prompt.trim() ? "hero-box filled" : "hero-box"}>
                <textarea
                  className="hero-input"
                  value={prompt}
                  onChange={(event) => setPrompt(event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter" && !event.shiftKey) {
                      event.preventDefault();
                      if (!busy && prompt.trim()) {
                        event.currentTarget.form?.requestSubmit();
                      }
                    }
                  }}
                  maxLength={2000}
                  rows={4}
                  aria-label="需求"
                  placeholder="描述你想做的页面"
                  autoComplete="off"
                  required
                />
                <div className="hero-bar">
                  <button
                    className="composer-send"
                    type="submit"
                    disabled={busy || !prompt.trim()}
                    aria-label={busy ? "正在生成" : "生成页面"}
                  >
                    <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true" focusable="false">
                      <path
                        d="M8 12.5V3.5M4.8 6.6 8 3.4l3.2 3.2"
                        fill="none"
                        stroke="currentColor"
                        strokeWidth="1.7"
                        strokeLinecap="round"
                        strokeLinejoin="round"
                      />
                    </svg>
                  </button>
                </div>
              </div>
              <div className="chips">
                <span className="chips-label">试试这些</span>
                {EXAMPLES.map((example) => (
                  <button
                    key={example.label}
                    type="button"
                    className={prompt === example.prompt ? "chip on" : "chip"}
                    onClick={() => setPrompt(example.prompt)}
                  >
                    {example.label}
                  </button>
                ))}
              </div>
            </form>
            <section className="dash-list">
              <h2>最近</h2>
              {!!projects.length && (
                <ul>
                  {projects.map((item) => (
                    <li key={item.id} className="project-row">
                      {renamingId === item.id ? (
                        <form
                          className="project rename"
                          onSubmit={(event) => {
                            event.preventDefault();
                            void saveRename(item.id);
                          }}
                        >
                          <input
                            value={renameDraft}
                            onChange={(event) => setRenameDraft(event.target.value)}
                            maxLength={40}
                            aria-label="新标题"
                            autoFocus
                            onKeyDown={(event) => {
                              if (event.key === "Escape") {
                                setRenamingId(null);
                                setRenameDraft("");
                              }
                            }}
                          />
                          <button type="submit" className="text-btn">
                            保存
                          </button>
                          <button
                            type="button"
                            className="text-btn"
                            onClick={() => {
                              setRenamingId(null);
                              setRenameDraft("");
                            }}
                          >
                            取消
                          </button>
                        </form>
                      ) : (
                        <div className={deletingId === item.id ? "project is-deleting" : "project"}>
                          <button
                            type="button"
                            className="project-open"
                            onClick={() => openProject(item.id)}
                            disabled={deletingId === item.id}
                            aria-busy={deletingId === item.id}
                          >
                            <span className="project-title">{item.title}</span>
                            <span className="project-meta">
                              {deletingId === item.id ? (
                                <>
                                  <span className="boot-spinner" aria-hidden="true" />
                                  <span className="project-status">删除中</span>
                                </>
                              ) : (
                                <>
                                  <span className={"project-status status-" + item.status}>
                                    {STATUS[item.status] || item.status}
                                  </span>
                                  {item.updated_at ? (
                                    <span className="project-time">{formatRelativeTime(item.updated_at)}</span>
                                  ) : null}
                                </>
                              )}
                            </span>
                          </button>
                          <ProjectMenu
                            open={menuId === item.id}
                            onToggle={() => {
                              if (deletingId) return;
                              setMenuId(menuId === item.id ? null : item.id);
                            }}
                            onClose={() => setMenuId(null)}
                            onRename={() => startRename(item)}
                            onDelete={() => void onDeleteProject(item.id)}
                          />
                        </div>
                      )}
                    </li>
                  ))}
                </ul>
              )}
              {!projects.length && <p className="muted">还没有最近项目。</p>}
            </section>
          </div>
          <p className="footnote">页面保存在这台浏览器对应的工作区里，刷新之后还在。</p>
        </main>
      )}
      {ready && current && !opening && !mobilePreview && (
        <main className="workspace chat-only" aria-busy={busy}>
          <p className="sr" aria-live="polite">
            {busy ? "正在生成，请稍等。" : error || ""}
          </p>
          <section className="chat" aria-label="对话">
            <div className="chat-scroll">
              {error && (
                <p className="banner" role="alert">
                  {error}
                </p>
              )}
              {current.error && <p className="banner">{current.error}</p>}
              <ol className="transcript">
                {thread.map((item) => {
                  const fromUser =
                    item.kind === "message" &&
                    (item.message.author === "user" || item.message.role === "user");
                  return (
                    <li
                      key={item.id}
                      id={item.kind === "version" ? "thread-version-" + item.version.id : undefined}
                      className={fromUser ? "row user" : "row agent"}
                    >
                      {item.kind === "message" ? (
                        <MessageView
                          message={item.message}
                          openThink={false}
                        />
                      ) : (
                        <VersionCard
                          version={item.version}
                          viewing={item.version.id === viewingId}
                          disabled={busy}
                          downloadHref={downloadUrl(current.id, item.version.id)}
                          copied={copiedToken === item.version.share_token}
                          onView={() => void onOpenPreview(item.version.id)}
                          onCopyShare={() => {
                            if (item.version.share_token) void onCopyShare(item.version.share_token);
                          }}
                        />
                      )}
                    </li>
                  );
                })}
              </ol>
              {busy && busyLabel && <PendingSteps label={busyLabel} />}
              <div ref={chatEndRef} />
            </div>
            <div className="chat-dock">
              <Composer
                value={instruction}
                busy={busy || !viewing}
                onChange={setInstruction}
                onSubmit={onIterate}
              />
            </div>
          </section>
          <section className="preview desktop-preview" aria-label="页面预览">
            {viewing ? (
              <div className="preview-stage">
                <Frame projectId={current.id} version={viewing} />
              </div>
            ) : (
              <div className="empty-preview">
                <p>页面会出现在这里。</p>
              </div>
            )}
          </section>
        </main>
      )}
      {ready && current && !opening && mobilePreview && viewing && (
        <main className="preview-page" aria-busy={busy} aria-label="页面预览">
          <button
            type="button"
            className="preview-back-float"
            onClick={closeMobilePreview}
            aria-label="返回对话"
          >
            <span className="back-chevron" aria-hidden="true">
              ‹
            </span>
          </button>
          <section className="preview preview-page-stage">
            <Frame projectId={current.id} version={viewing} />
          </section>
        </main>
      )}
    </div>
  );
}
