/* 问枝 · 会分叉的聊天 — 前端逻辑（无框架、无构建步骤） */
(() => {
  "use strict";

  const MAX_CHARS = 8000;
  const DEFAULT_BASE_URL = "https://api.deepseek.com";
  const DEFAULT_MODEL = "deepseek-flash";
  const DEFAULT_COMPRESS_THRESHOLD = 258000;
  const DEFAULT_COMPRESS_KEEP_RECENT = 2;
  const MIN_COMPRESS_THRESHOLD = 500;
  const MAX_COMPRESS_THRESHOLD = 900000;
  const MIN_KEEP_RECENT_TURNS = 1;
  const MAX_KEEP_RECENT_TURNS = 10;
  const DEFAULT_THINKING_ENABLED = true;
  const DEFAULT_REASONING_EFFORT = "high";
  const UI_REASONING_EFFORTS = ["low", "high", "max"];
  const VOICE_SAMPLE_RATE = 16000;
  const MAX_RECORD_SECONDS = 120;
  const CHAIN_FOLD_MIN_HIDDEN = 2; // 连续单链至少隐藏 2 个中间问题时，才收成摘要
  const UI_STORAGE_PREFIX = "chatTree.ui.v1";
  const DEFAULT_SIDEBAR_WIDTH = 300;
  const MIN_SIDEBAR_WIDTH = 240;
  const MAX_SIDEBAR_WIDTH = 520;
  const MIN_MAIN_WIDTH = 420;
  const SIDEBAR_WIDTH_STORAGE_KEY = `${UI_STORAGE_PREFIX}.sidebarWidth`;
  const THEME_STORAGE_KEY = `${UI_STORAGE_PREFIX}.theme`;
  const FULL_MAP_MIN_SCALE = 0.08;
  const FULL_MAP_OPEN_MIN_SCALE = 0.55;
  const FULL_MAP_MAX_SCALE = 2.4;
  const FULL_MAP_NODE_W = 264;
  const FULL_MAP_NODE_H = 116;
  const FULL_MAP_H_GAP = 64;
  const FULL_MAP_V_GAP = 18;
  const FULL_MAP_PAD = 44;

  const BRAND_SVG = `
    <svg viewBox="0 0 40 40" fill="none" aria-hidden="true">
      <path d="M20 34V13" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"/>
      <path d="M20 21c-5.2 0-8.5-3-10-8" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"/>
      <path d="M20 16c4.4 0 7.6-2.6 9-7" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"/>
      <circle cx="10" cy="12.5" r="2.8" fill="currentColor"/>
      <circle cx="29.2" cy="8.5" r="2.8" fill="currentColor"/>
      <circle cx="20" cy="11" r="2.8" fill="currentColor"/>
    </svg>`;

  const ICONS = {
    branchSmall: `<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M6 4v6a4 4 0 004 4h5M12 11l3 3-3 3" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/><circle cx="6" cy="4" r="1.8" fill="currentColor"/></svg>`,
    arrowUpRight: `<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M7 17L17 7M9 7h8v8" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>`,
    plus: `<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M12 5v14M5 12h14" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"/></svg>`,
    emptyTree: `<svg viewBox="0 0 48 48" fill="none" aria-hidden="true"><path d="M24 40V22" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/><path d="M24 30c-6 0-10-3.2-12-9" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/><path d="M24 26c5 0 9-2.8 11-7.5" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/><circle cx="24" cy="40" r="2" fill="currentColor"/><circle cx="12" cy="21" r="2.4" stroke="currentColor" stroke-width="1.6"/><circle cx="35" cy="18.5" r="2.4" stroke="currentColor" stroke-width="1.6"/></svg>`,
    info: `<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><circle cx="12" cy="12" r="9" stroke="currentColor" stroke-width="1.7"/><path d="M12 11v5M12 7.6v.2" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"/></svg>`,
    success: `<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><circle cx="12" cy="12" r="9" stroke="currentColor" stroke-width="1.7"/><path d="M8 12.2l2.7 2.7L16 9.5" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/></svg>`,
    error: `<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M12 4.5l9 15.5H3L12 4.5z" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"/><path d="M12 10v4.2M12 16.8v.2" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"/></svg>`,
    chevronDown: `<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M6.5 9l5.5 5.5L17.5 9" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></svg>`,
    more: `<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><circle cx="5" cy="12" r="1.7"/><circle cx="12" cy="12" r="1.7"/><circle cx="19" cy="12" r="1.7"/></svg>`,
    check: `<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M5 12.6l4.4 4.4L19 7.2" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>`,
    closeSmall: `<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M6.5 6.5l11 11M17.5 6.5l-11 11" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"/></svg>`,
    chainCaret: `<svg class="chain-caret" viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M6.5 9l5.5 5.5L17.5 9" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></svg>`,
    globe: `<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><circle cx="12" cy="12" r="8.5" stroke="currentColor" stroke-width="1.7"/><path d="M3.5 12h17M12 3.5c2.4 2.3 3.7 5.2 3.7 8.5s-1.3 6.2-3.7 8.5c-2.4-2.3-3.7-5.2-3.7-8.5s1.3-6.2 3.7-8.5z" stroke="currentColor" stroke-width="1.5"/></svg>`,
    copy: `<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><rect x="9" y="9" width="10" height="11" rx="2" stroke="currentColor" stroke-width="1.8"/><path d="M15 9V6.5A1.5 1.5 0 0013.5 5h-7A1.5 1.5 0 005 6.5v9A1.5 1.5 0 006.5 17H9" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>`,
    moon: `<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M20 15.2A8 8 0 019.3 4.6 8.4 8.4 0 1020 15.2z" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>`,
    sun: `<svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><circle cx="12" cy="12" r="4" stroke="currentColor" stroke-width="1.8"/><path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6l1.4 1.4M17 17l1.4 1.4M18.4 5.6L17 7M7 17l-1.4 1.4" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>`,
  };

  const state = {
    theme: "dark",
    settings: null,
    trees: [],
    treeId: null,
    tree: null,
    nodes: [],
    byNode: new Map(),
    checkpoints: [],
    currentId: null,
    replyTargetId: null,
    pending: null,
    busy: false,
    modalOpen: false,
    settingsBusy: false,
    settingsTesting: false,
    settingsSaving: false,
    expandedChains: new Set(),
    foldLongChains: false,
    menuNodeId: null,
    editingNodeId: null,
    renameDraft: "",
    renameSaving: false,
    sidebarWidth: DEFAULT_SIDEBAR_WIDTH,
    resizingSidebar: false,
    openBranchLevel: null,
    fullMapOpen: false,
    fullMapLayout: null,
    fullMapView: { scale: 1, x: 0, y: 0 },
    fullMapDrag: null,
    fullMapSuppressClick: false,
    fullMapReturnFocus: null,
    contextBusy: null,
    summaryOpen: false,
    summaryReturnFocus: null,
    summaryCheckpointId: null,
    monitorOpen: false,
    monitorReturnFocus: null,
    webSearchEnabled: false,
    thinkingSaving: false,
    recording: false,
    voiceBusy: false,
    voiceStarting: false,
    mediaRecorder: null,
    mediaStream: null,
    voiceChunks: [],
    voiceStartedAt: 0,
    voiceTimer: null,
    voiceCancel: false,
  };

  const refs = {};

  function cacheRefs() {
    refs.sidebar = document.getElementById("sidebar");
    refs.sidebarResizer = document.getElementById("sidebar-resizer");
    refs.sidebarScrim = document.getElementById("sidebar-scrim");
    refs.menuBtn = document.getElementById("menu-btn");
    refs.sidebarCloseBtn = document.getElementById("sidebar-close-btn");
    refs.sidebarFootNote = document.getElementById("sidebar-foot-note");
    refs.newTreeBtn = document.getElementById("new-tree-btn");
    refs.topNewBtn = document.getElementById("top-new-btn");
    refs.themeToggle = document.getElementById("theme-toggle");
    refs.themeToggleIcon = document.getElementById("theme-toggle-icon");
    refs.themeToggleText = document.getElementById("theme-toggle-text");
    refs.treeSelect = document.getElementById("tree-select");
    refs.deleteTreeBtn = document.getElementById("delete-tree-btn");
    refs.treeMeta = document.getElementById("tree-meta");
    refs.treeMap = document.getElementById("tree-map");
    refs.openFullMapBtn = document.getElementById("open-full-map-btn");
    refs.fullMapCount = document.getElementById("full-map-count");
    refs.nodeMenu = document.getElementById("node-menu");
    refs.nodeMenuRename = document.getElementById("node-menu-rename");
    refs.nodeMenuRenameText = document.getElementById("node-menu-rename-text");
    refs.nodeMenuDelete = document.getElementById("node-menu-delete");
    refs.nodeMenuDeleteText = document.getElementById("node-menu-delete-text");
    refs.modelChip = document.getElementById("model-chip");
    refs.modelDot = document.getElementById("model-dot");
    refs.modelChipText = document.getElementById("model-chip-text");
    refs.treeTitle = document.getElementById("tree-title");
    refs.treeSubtitle = document.getElementById("tree-subtitle");
    refs.setupBanner = document.getElementById("setup-banner");
    refs.bannerSettingsBtn = document.getElementById("banner-settings-btn");
    refs.contextBar = document.getElementById("context-bar");
    refs.contextText = document.getElementById("context-text");
    refs.contextMeter = document.getElementById("context-meter");
    refs.contextMeterFill = document.getElementById("context-meter-fill");
    refs.contextMeterLabel = document.getElementById("context-meter-label");
    refs.contextMonitorBtn = document.getElementById("context-monitor-btn");
    refs.contextViewBtn = document.getElementById("context-view-btn");
    refs.contextRestoreBtn = document.getElementById("context-restore-btn");
    refs.contextCompressBtn = document.getElementById("context-compress-btn");
    refs.chatScroll = document.getElementById("chat-scroll");
    refs.welcome = document.getElementById("welcome");
    refs.conversation = document.getElementById("conversation");
    refs.replyTarget = document.getElementById("reply-target");
    refs.replyTargetText = document.getElementById("reply-target-text");
    refs.replyTargetCancel = document.getElementById("reply-target-cancel");
    refs.composer = document.getElementById("composer");
    refs.composerInput = document.getElementById("composer-input");
    refs.sendBtn = document.getElementById("send-btn");
    refs.voiceBtn = document.getElementById("voice-btn");
    refs.voiceBtnText = document.getElementById("voice-btn-text");
    refs.webSearchBtn = document.getElementById("web-search-btn");
    refs.thinkingBtn = document.getElementById("thinking-btn");
    refs.thinkingBtnText = document.getElementById("thinking-btn-text");
    refs.thinkingEffortSelect = document.getElementById("thinking-effort-select");
    refs.readonlyBadge = document.getElementById("readonly-badge");
    refs.readonlyBadgeText = document.getElementById("readonly-badge-text");
    refs.composerTip = document.getElementById("composer-tip");
    refs.charCount = document.getElementById("char-count");
    refs.toastRegion = document.getElementById("toast-region");
    refs.settingsModal = document.getElementById("settings-modal");
    refs.settingsForm = document.getElementById("settings-form");
    refs.settingsCloseBtn = document.getElementById("settings-close-btn");
    refs.settingsBaseUrl = document.getElementById("settings-base-url");
    refs.settingsApiKey = document.getElementById("settings-api-key");
    refs.settingsModel = document.getElementById("settings-model");
    refs.settingsAutoCompress = document.getElementById("settings-auto-compress");
    refs.settingsCompressThreshold = document.getElementById("settings-compress-threshold");
    refs.settingsCompressKeepRecent = document.getElementById("settings-compress-keep-recent");
    refs.settingsWebSearchEnabled = document.getElementById("settings-web-search-enabled");
    refs.settingsVoiceInputEnabled = document.getElementById("settings-voice-input-enabled");
    refs.apiKeyHelp = document.getElementById("api-key-help");
    refs.settingsFeedback = document.getElementById("settings-feedback");
    refs.settingsClearKeyBtn = document.getElementById("settings-clear-key-btn");
    refs.settingsTestBtn = document.getElementById("settings-test-btn");
    refs.settingsSaveBtn = document.getElementById("settings-save-btn");
    refs.modalBackdrop = refs.settingsModal.querySelector(".modal-backdrop");
    refs.fullMap = document.getElementById("full-map");
    refs.fullMapBackdrop = document.getElementById("full-map-backdrop");
    refs.fullMapTitle = document.getElementById("full-map-title");
    refs.fullMapSubtitle = document.getElementById("full-map-subtitle");
    refs.fullMapCloseBtn = document.getElementById("full-map-close-btn");
    refs.fullMapViewport = document.getElementById("full-map-viewport");
    refs.fullMapStage = document.getElementById("full-map-stage");
    refs.fullMapLinks = document.getElementById("full-map-links");
    refs.fullMapNodes = document.getElementById("full-map-nodes");
    refs.fullMapZoomInBtn = document.getElementById("full-map-zoom-in-btn");
    refs.fullMapZoomOutBtn = document.getElementById("full-map-zoom-out-btn");
    refs.fullMapZoomLabel = document.getElementById("full-map-zoom-label");
    refs.fullMapFitBtn = document.getElementById("full-map-fit-btn");
    refs.fullMapFoldBtn = document.getElementById("fold-chains-btn");
    refs.summaryModal = document.getElementById("summary-modal");
    refs.summaryBackdrop = document.getElementById("summary-backdrop");
    refs.summaryTitle = document.getElementById("summary-title");
    refs.summarySubtitle = document.getElementById("summary-subtitle");
    refs.summaryMeta = document.getElementById("summary-meta");
    refs.summaryContent = document.getElementById("summary-content");
    refs.summaryCloseBtn = document.getElementById("summary-close-btn");
    refs.summaryCloseFootBtn = document.getElementById("summary-close-foot-btn");
    refs.summaryRestoreBtn = document.getElementById("summary-restore-btn");
    refs.contextMonitorModal = document.getElementById("context-monitor-modal");
    refs.contextMonitorBackdrop = document.getElementById("context-monitor-backdrop");
    refs.contextMonitorBody = document.getElementById("context-monitor-body");
    refs.contextMonitorCloseBtn = document.getElementById("context-monitor-close-btn");
    refs.contextMonitorCloseFootBtn = document.getElementById("context-monitor-close-foot-btn");
    refs.contextMonitorCompressBtn = document.getElementById("context-monitor-compress-btn");
    refs.contextMonitorViewBtn = document.getElementById("context-monitor-view-btn");
    refs.exampleChips = Array.from(document.querySelectorAll(".example-chip"));
  }

  // ------------------------------------------------------------------
  // 小工具
  // ------------------------------------------------------------------

  async function api(path, options = {}) {
    const opts = { ...options, headers: { Accept: "application/json", ...(options.headers || {}) } };
    if (options.body) opts.headers["Content-Type"] = "application/json";
    let response;
    try {
      response = await fetch(path, opts);
    } catch (_err) {
      const error = new Error("连接不上本地服务，请确认「问枝」仍在运行。");
      error.status = 0;
      throw error;
    }
    let data = null;
    const contentType = response.headers.get("content-type") || "";
    if (contentType.includes("application/json")) {
      try {
        data = await response.json();
      } catch (_err) {
        data = null;
      }
    }
    if (!response.ok) {
      const error = new Error((data && data.error) || `请求失败（HTTP ${response.status}）`);
      error.status = response.status;
      error.data = data;
      throw error;
    }
    return data;
  }

  function snippet(text, max = 34) {
    const plain = String(text || "")
      .replace(/```[\s\S]*?```/g, " ")
      .replace(/[#>*_`~\-\[\]\(\)!]/g, " ")
      .replace(/\s+/g, " ")
      .trim();
    if (!plain) return "";
    return plain.length > max ? plain.slice(0, max) + "…" : plain;
  }

  function dedupeFollowUps(value) {
    if (!Array.isArray(value)) return [];
    return value.filter((item) => typeof item === "string" && item.trim());
  }

  function readUiStorage(key, fallback) {
    try {
      const raw = window.localStorage.getItem(key);
      return raw === null ? fallback : JSON.parse(raw);
    } catch (_err) {
      return fallback;
    }
  }

  function writeUiStorage(key, value) {
    try {
      window.localStorage.setItem(key, JSON.stringify(value));
    } catch (_err) {
      // 隐私模式或存储已满时忽略：折叠状态仍保留在当前页面内存里。
    }
  }

  function defaultNodeLabel(node) {
    return " ".concat(String(node.content || "")).replace(/\s+/g, " ").trim();
  }

  function nodeLabel(node) {
    const custom = typeof node.title === "string" ? node.title.trim() : "";
    return custom || defaultNodeLabel(node);
  }

  function chainStorageKey(kind, treeId) {
    return `${UI_STORAGE_PREFIX}.${kind}.${treeId}`;
  }

  function loadTreeUiState(treeId) {
    const expanded = readUiStorage(chainStorageKey("expanded", treeId), []);
    state.expandedChains = new Set(Array.isArray(expanded) ? expanded.filter((id) => typeof id === "string") : []);
    state.openBranchLevel = null;
  }

  function persistTreeUiState() {
    if (!state.treeId) return;
    writeUiStorage(chainStorageKey("expanded", state.treeId), Array.from(state.expandedChains));
  }

  const KATEX_RENDER_OPTIONS = { throwOnError: false, strict: "ignore" };

  function escapeHtml(value) {
    return String(value).replace(/[&<>"']/g, (ch) => ({
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#39;",
    })[ch]);
  }

  function hasKatex() {
    return Boolean(window.katex && typeof window.katex.renderToString === "function");
  }

  function renderKatex(tex, displayMode) {
    if (!hasKatex()) return "";
    try {
      return window.katex.renderToString(tex, { ...KATEX_RENDER_OPTIONS, displayMode: Boolean(displayMode) });
    } catch (err) {
      console.warn("KaTeX 渲染失败，保留公式原文：", err);
      return "";
    }
  }

  function isUsableInlineDollarMath(src, match) {
    const content = match[1];
    if (!content.trim() || /^\s|\s$/.test(content)) return false;
    // "$5 和 $10" 这类价格不是公式：闭合的 $ 后面紧跟数字时不当成行内公式。
    return !/^\d/.test(src.charAt(match[0].length));
  }

  function mathTokenAt(src) {
    if (!hasKatex()) return null;
    let match = /^\$\$([\s\S]+?)\$\$/.exec(src);
    if (match && match[1].trim()) {
      return { raw: match[0], text: match[1].trim(), displayMode: true };
    }
    match = /^\$([^\n$]+?)\$/.exec(src);
    if (match && isUsableInlineDollarMath(src, match)) {
      return { raw: match[0], text: match[1], displayMode: false };
    }
    match = /^\\\(([\s\S]+?)\\\)/.exec(src);
    if (match && match[1].trim()) {
      return { raw: match[0], text: match[1].trim(), displayMode: false };
    }
    match = /^\\\[([\s\S]+?)\\\]/.exec(src);
    if (match && match[1].trim()) {
      return { raw: match[0], text: match[1].trim(), displayMode: true };
    }
    return null;
  }

  const blockMathExtension = {
    name: "blockMath",
    level: "block",
    start(src) {
      const match = /^ {0,3}(?:\$\$|\\\[)/m.exec(src);
      return match ? match.index : undefined;
    },
    tokenizer(src) {
      if (!hasKatex()) return;
      let match = /^ {0,3}\$\$([\s\S]+?)\$\$[ \t]*(?:\n+|$)/.exec(src);
      if (match && match[1].trim()) {
        return { type: "blockMath", raw: match[0], text: match[1].trim(), displayMode: true };
      }
      match = /^ {0,3}\\\[([\s\S]+?)\\\][ \t]*(?:\n+|$)/.exec(src);
      if (match && match[1].trim()) {
        return { type: "blockMath", raw: match[0], text: match[1].trim(), displayMode: true };
      }
    },
    renderer(token) {
      return (renderKatex(token.text, true) || escapeHtml(token.raw || "")) + "\n";
    },
  };

  const inlineMathExtension = {
    name: "inlineMath",
    level: "inline",
    start(src) {
      const match = /\$|\\\(|\\\[/.exec(src);
      return match ? match.index : undefined;
    },
    tokenizer(src) {
      const token = mathTokenAt(src);
      return token ? { type: "inlineMath", ...token } : undefined;
    },
    renderer(token) {
      return renderKatex(token.text, token.displayMode) || escapeHtml(token.raw || "");
    },
  };

  if (window.marked && typeof window.marked.use === "function" && hasKatex()) {
    window.marked.use({ extensions: [blockMathExtension, inlineMathExtension] });
  }

  function renderMarkdown(text) {
    const source = String(text || "");
    try {
      if (window.marked && window.DOMPurify) {
        const html = window.marked.parse(source, { gfm: true, breaks: true });
        return window.DOMPurify.sanitize(html, { USE_PROFILES: { html: true, mathMl: true } });
      }
    } catch (err) {
      console.error("Markdown 渲染失败，退化为纯文本：", err);
    }
    const holder = document.createElement("div");
    holder.textContent = source;
    return holder.innerHTML.replace(/\n/g, "<br>");
  }

  function renderInlineRichText(text) {
    const source = String(text || "");
    try {
      if (window.marked && window.DOMPurify) {
        const html = window.marked.parseInline(source, { gfm: true, breaks: false });
        return window.DOMPurify.sanitize(html, {
          USE_PROFILES: { html: true, mathMl: true },
          FORBID_TAGS: ["a"],
        });
      }
    } catch (err) {
      console.error("行内 Markdown 渲染失败，退化为纯文本：", err);
    }
    const holder = document.createElement("div");
    holder.textContent = source;
    return holder.innerHTML;
  }

  // 用户气泡保持纯文本语义（不解析 Markdown），但把其中的 LaTeX 公式画出来。
  function renderPlainTextWithMath(text) {
    const source = String(text || "");
    if (!hasKatex()) return escapeHtml(source);
    const isEscaped = (index) => {
      let backslashes = 0;
      for (let i = index - 1; i >= 0 && source.charAt(i) === "\\"; i -= 1) backslashes += 1;
      return backslashes % 2 === 1;
    };
    let html = "";
    let index = 0;
    while (index < source.length) {
      const candidates = [source.indexOf("$", index), source.indexOf("\\(", index), source.indexOf("\\[", index)].filter(
        (position) => position >= 0
      );
      if (!candidates.length) {
        html += escapeHtml(source.slice(index));
        break;
      }
      const next = Math.min(...candidates);
      html += escapeHtml(source.slice(index, next));
      if (isEscaped(next)) {
        html += escapeHtml(source.charAt(next));
        index = next + 1;
        continue;
      }
      const token = mathTokenAt(source.slice(next));
      if (!token) {
        html += escapeHtml(source.charAt(next));
        index = next + 1;
        continue;
      }
      html += renderKatex(token.text, token.displayMode) || escapeHtml(token.raw);
      index = next + token.raw.length;
    }
    return html;
  }

  function hardenLinks(container) {
    container.querySelectorAll("a").forEach((anchor) => {
      const href = anchor.getAttribute("href") || "";
      if (!/^(https?:|mailto:)/i.test(href)) {
        anchor.removeAttribute("href");
      } else {
        anchor.setAttribute("target", "_blank");
        anchor.setAttribute("rel", "noopener noreferrer");
      }
    });
  }

  function showToast(message, type = "info", duration = 6000) {
    const el = document.createElement("div");
    el.className = `toast ${type}`;
    el.setAttribute("role", type === "error" ? "alert" : "status");
    const iconKey = type === "error" ? "error" : type === "success" ? "success" : "info";
    el.innerHTML = ICONS[iconKey];
    const span = document.createElement("span");
    span.textContent = message;
    el.appendChild(span);
    el.title = "点击关闭";
    el.addEventListener("click", () => dismissToast(el));
    refs.toastRegion.appendChild(el);
    window.setTimeout(() => dismissToast(el), duration);
  }

  function dismissToast(el) {
    if (!el || !el.isConnected) return;
    el.classList.add("leaving");
    window.setTimeout(() => el.remove(), 220);
  }

  async function copyTextToClipboard(text) {
    if (navigator.clipboard && window.isSecureContext) {
      try {
        await navigator.clipboard.writeText(text);
        return true;
      } catch (err) {
        // 没有权限、浏览器较旧等情况继续尝试下面的兼容方案。
      }
    }
    const area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.top = "0";
    area.style.left = "-9999px";
    area.style.opacity = "0";
    const previousFocus = document.activeElement;
    document.body.appendChild(area);
    let copied = false;
    try {
      area.focus();
      area.select();
      area.setSelectionRange(0, area.value.length);
      copied = typeof document.execCommand === "function" && document.execCommand("copy");
    } catch (err) {
      copied = false;
    } finally {
      area.remove();
      if (previousFocus && typeof previousFocus.focus === "function") {
        previousFocus.focus({ preventScroll: true });
      }
    }
    return copied;
  }

  function applyTheme(theme, { persist = true } = {}) {
    const next = theme === "dark" ? "dark" : "light";
    state.theme = next;
    document.documentElement.dataset.theme = next;
    const dark = next === "dark";
    const label = dark ? "切换到亮色主题" : "切换到暗色主题";
    if (refs.themeToggle) {
      refs.themeToggle.setAttribute("aria-label", label);
      refs.themeToggle.title = label;
    }
    if (refs.themeToggleIcon) {
      refs.themeToggleIcon.innerHTML = dark ? ICONS.sun : ICONS.moon;
    }
    if (refs.themeToggleText) {
      refs.themeToggleText.textContent = dark ? "亮色" : "暗色";
    }
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", dark ? "#0f1714" : "#1f3d32");
    if (persist) writeUiStorage(THEME_STORAGE_KEY, next);
  }

  // ------------------------------------------------------------------
  // 状态与路径
  // ------------------------------------------------------------------

  function rebuildIndex() {
    state.byNode = new Map(state.nodes.map((node) => [node.id, node]));
  }

  function applyTree(tree) {
    const previousTreeId = state.treeId;
    state.tree = tree;
    state.treeId = tree.id;
    state.nodes = Array.isArray(tree.nodes) ? tree.nodes : [];
    state.checkpoints = Array.isArray(tree.checkpoints) ? tree.checkpoints : [];
    state.nodes.forEach((node) => {
      node.follow_ups = dedupeFollowUps(node.follow_ups);
    });
    rebuildIndex();
    if (previousTreeId !== tree.id) {
      loadTreeUiState(tree.id);
      state.contextBusy = null;
      if (state.summaryOpen) closeSummaryModal({ restoreFocus: false });
      if (state.monitorOpen) closeContextMonitor({ restoreFocus: false });
    }
  }

  function pathTo(nodeId) {
    const result = [];
    let cursor = nodeId;
    let guard = 0;
    while (cursor && guard < 5000) {
      const node = state.byNode.get(cursor);
      if (!node) break;
      result.push(node);
      cursor = node.parent_id;
      guard += 1;
    }
    return result.reverse();
  }

  /**
   * 分支地图里的层级：user 问题 → 它下面 assistant 回答再长出的新 user 问题。
   * 返回 Map<userNodeId, userNode[]>。
   */
  function buildUserChildren() {
    const children = new Map();
    const rootUsers = [];
    for (const node of state.nodes) {
      if (node.role !== "user") continue;
      if (!node.parent_id) {
        rootUsers.push(node);
        continue;
      }
      const assistantParent = state.byNode.get(node.parent_id);
      const ownerId = assistantParent && assistantParent.parent_id;
      if (!ownerId) continue;
      if (!children.has(ownerId)) children.set(ownerId, []);
      children.get(ownerId).push(node);
    }
    return { children, rootUsers };
  }

  function lastAssistantOf(userId) {
    const matches = state.nodes.filter((node) => node.role === "assistant" && node.parent_id === userId);
    return matches.length ? matches[matches.length - 1] : null;
  }

  function latestViewableNode(nodes) {
    for (let i = nodes.length - 1; i >= 0; i -= 1) {
      if (nodes[i].role === "assistant") return nodes[i].id;
    }
    return nodes.length ? nodes[nodes.length - 1].id : null;
  }

  /**
   * 从 firstChild 开始，沿着「只有一个孩子」的方向一直走到端点（叶子或分叉点）。
   * 返回完整链 [firstChild, ..., endpoint]；端点本身不在折叠隐藏范围内。
   */
  function collectUnaryChain(firstChild, children) {
    const chain = [firstChild];
    let current = firstChild;
    let guard = 0;
    while (guard < 2000) {
      const kids = children.get(current.id) || [];
      if (kids.length !== 1) break;
      current = kids[0];
      chain.push(current);
      guard += 1;
    }
    return chain;
  }

  /** 当前正在看的完整节点路径（含 user / assistant）。 */
  function currentViewingPath() {
    const target = state.pending ? state.pending.parentId : state.currentId;
    return target ? pathTo(target) : [];
  }

  /** 当前路径上的问题节点（分支地图/全图里的节点都对应 user 问题）。 */
  function currentPathUsers() {
    return currentViewingPath().filter((node) => node.role === "user");
  }

  function siblingsOf(node, children, rootUsers) {
    if (!node.parent_id) return rootUsers;
    const assistantParent = state.byNode.get(node.parent_id);
    const ownerId = assistantParent && assistantParent.parent_id;
    if (!ownerId) return [node];
    return children.get(ownerId) || [node];
  }

  /** 每个问题在同级里的位置：{ index: 2, total: 5 }。 */
  function buildBranchPositions(children, rootUsers) {
    const positions = new Map();
    rootUsers.forEach((node, index) => positions.set(node.id, { index: index + 1, total: rootUsers.length }));
    children.forEach((kids) => {
      kids.forEach((node, index) => positions.set(node.id, { index: index + 1, total: kids.length }));
    });
    return positions;
  }

  /**
   * 同级切换里的长名称拆成「开头一行 + 结尾一行」，确保只有尾部不同的兄弟
   * 分支（例如一长串「输出A / 输出B」）也能一眼区分。
   */
  function splitSiblingLabel(text) {
    const plain = String(text || "").replace(/\s+/g, " ").trim();
    if (plain.length <= 16) return { head: plain, tail: "" };
    const tailLength = Math.min(8, Math.floor(plain.length / 2));
    const headLength = Math.max(10, plain.length - tailLength - 4);
    return {
      head: `${plain.slice(0, headLength).trimEnd()}…`,
      tail: `…${plain.slice(-tailLength)}`,
    };
  }

  /**
   * 全图开启「折叠长链」时，确保当前正在看的路径不会被收进摘要里。
   */
  function revealActiveChainInFold() {
    if (!state.foldLongChains) return;
    const pathUsers = currentPathUsers();
    const pathIds = new Set(pathUsers.map((node) => node.id));
    const { children } = buildUserChildren();
    for (const node of pathUsers) {
      const kids = children.get(node.id) || [];
      if (kids.length !== 1) continue;
      const chain = collectUnaryChain(kids[0], children);
      const hidden = chain.slice(0, -1);
      if (hidden.length >= CHAIN_FOLD_MIN_HIDDEN && hidden.some((item) => pathIds.has(item.id))) {
        state.expandedChains.add(hidden[0].id);
      }
    }
    persistTreeUiState();
  }

  async function refreshTrees() {
    const result = await api("/api/trees");
    state.trees = Array.isArray(result.trees) ? result.trees : [];
  }

  function upsertTreeSummary(tree) {
    const summary = {
      id: tree.id,
      title: tree.title,
      created_at: tree.created_at,
      updated_at: tree.updated_at,
      question_count: tree.question_count,
    };
    state.trees = [summary, ...state.trees.filter((item) => item.id !== tree.id)].sort((a, b) =>
      String(b.updated_at || "").localeCompare(String(a.updated_at || ""))
    );
  }

  // ------------------------------------------------------------------
  // 渲染：头部、侧栏
  // ------------------------------------------------------------------

  function renderAll() {
    closeNodeMenu();
    renderHeader();
    renderContextBar();
    renderTreeSelect();
    renderTreeMap();
    renderConversation();
    renderComposer();
    renderSettingsSummary();
  }

  function renderHeader() {
    if (!state.treeId || !state.tree) {
      refs.treeTitle.textContent = "新的对话树";
      refs.treeSubtitle.textContent = "从一个问题开始，什么时候分叉由你决定";
      refs.treeMeta.textContent = "等待第一个问题";
      return;
    }
    refs.treeTitle.textContent = state.tree.title || "未命名对话树";
    const questionCount = state.nodes.filter((node) => node.role === "user").length;
    const { children } = buildUserChildren();
    let branchCount = 0;
    children.forEach((kids) => {
      if (kids.length > 1) branchCount += 1;
    });
    refs.treeMeta.textContent = `${questionCount} 个问题 · ${currentPathUsers().length} 层`;
    if (branchCount > 0) {
      refs.treeSubtitle.textContent = `${questionCount} 个问题 · ${branchCount} 个分叉点 · 每一条都只带着自己的来路`;
    } else if (questionCount <= 1) {
      refs.treeSubtitle.textContent = state.pending ? "正在生成第一条回答…" : "一条路径正在生长；答案下面的建议，点哪条才长哪枝";
    } else {
      refs.treeSubtitle.textContent = `${questionCount} 个问题 · 一条连续追问的路径`;
    }
  }

  function renderTreeSelect() {
    const select = refs.treeSelect;
    select.replaceChildren();
    if (!state.treeId) {
      const draft = document.createElement("option");
      draft.value = "";
      draft.textContent = state.trees.length ? "新的对话树（草稿）" : "还没有对话树";
      select.appendChild(draft);
    }
    for (const tree of state.trees) {
      const option = document.createElement("option");
      option.value = tree.id;
      option.textContent = tree.title || "未命名对话树";
      select.appendChild(option);
    }
    if (state.treeId) select.value = state.treeId;
    else select.value = "";
    select.disabled = state.busy || state.trees.length === 0;
    refs.deleteTreeBtn.hidden = !state.treeId;
    refs.deleteTreeBtn.disabled = state.busy;
  }

  function renderTreeMap() {
    const container = refs.treeMap;
    container.replaceChildren();
    const questionCount = state.nodes.filter((node) => node.role === "user").length;
    const pathUsers = currentPathUsers();
    container.dataset.totalQuestions = String(questionCount);
    container.dataset.pathDepth = String(pathUsers.length);
    refs.openFullMapBtn.disabled = !state.treeId || !state.nodes.length || state.busy;
    refs.fullMapCount.textContent = questionCount ? String(questionCount) : "";

    if (!state.nodes.length) {
      if (state.pending) {
        const pending = document.createElement("div");
        pending.className = "path-pending";
        pending.textContent = `正在生成：${snippet(state.pending.text, 26)}`;
        container.appendChild(pending);
        return;
      }
      const empty = document.createElement("div");
      empty.className = "tree-empty";
      empty.innerHTML = ICONS.emptyTree;
      const text = document.createElement("div");
      text.textContent = "还没有分支。提出第一个问题后，它会从这里长出来。";
      empty.appendChild(text);
      container.appendChild(empty);
      return;
    }

    if (state.editingNodeId && !pathUsers.some((node) => node.id === state.editingNodeId)) {
      state.editingNodeId = null;
      state.renameDraft = "";
    }
    if (state.openBranchLevel && !state.byNode.has(state.openBranchLevel)) state.openBranchLevel = null;

    const { children, rootUsers } = buildUserChildren();
    const positions = buildBranchPositions(children, rootUsers);
    const activeUserId = pathUsers.length ? pathUsers[pathUsers.length - 1].id : null;

    const buildRenameRow = (node) => {
      const row = document.createElement("div");
      row.className = "tree-rename-row";
      const input = document.createElement("input");
      input.type = "text";
      input.className = "tree-rename-input";
      input.maxLength = 60;
      input.value = state.renameDraft ?? (typeof node.title === "string" ? node.title : "");
      input.placeholder = `留空恢复默认：${snippet(defaultNodeLabel(node), 24)}`;
      input.setAttribute("aria-label", `重命名「${nodeLabel(node)}」`);
      input.addEventListener("input", () => {
        state.renameDraft = input.value;
      });
      input.addEventListener("keydown", (event) => {
        if (event.key === "Enter" && !event.isComposing && event.keyCode !== 229) {
          event.preventDefault();
          saveRename(node.id);
        } else if (event.key === "Escape") {
          event.preventDefault();
          event.stopPropagation();
          cancelRename();
        }
      });
      const save = document.createElement("button");
      save.type = "button";
      save.className = "tree-edit-btn";
      save.title = "保存名称（Enter）";
      save.setAttribute("aria-label", "保存名称");
      save.innerHTML = ICONS.check;
      save.addEventListener("click", () => saveRename(node.id));
      const cancel = document.createElement("button");
      cancel.type = "button";
      cancel.className = "tree-edit-btn";
      cancel.title = "取消（Esc）";
      cancel.setAttribute("aria-label", "取消重命名");
      cancel.innerHTML = ICONS.closeSmall;
      cancel.addEventListener("click", cancelRename);
      row.appendChild(input);
      row.appendChild(save);
      row.appendChild(cancel);
      return row;
    };

    const list = document.createElement("div");
    list.className = "path-list";
    list.setAttribute("role", "list");

    pathUsers.forEach((node, index) => {
      const item = document.createElement("div");
      item.className = "path-item";
      item.setAttribute("role", "listitem");
      item.dataset.pathNodeId = node.id;

      const row = document.createElement("div");
      row.className = "path-row";
      if (node.id === activeUserId) row.classList.add("active-row");
      if (index === 0) row.classList.add("is-root");

      const marker = document.createElement("span");
      marker.className = "path-marker";
      marker.setAttribute("aria-hidden", "true");
      const step = document.createElement("span");
      step.className = "path-step";
      step.textContent = String(index + 1);
      marker.appendChild(step);
      row.appendChild(marker);

      const siblings = siblingsOf(node, children, rootUsers);
      const position = positions.get(node.id) || { index: 1, total: siblings.length || 1 };
      const pos = { index: position.index, total: Math.max(position.total, siblings.length || 1) };

      if (state.editingNodeId === node.id) {
        row.appendChild(buildRenameRow(node));
      } else {
        const nodeButton = document.createElement("button");
        nodeButton.type = "button";
        nodeButton.className = "path-node";
        nodeButton.dataset.nodeId = node.id;
        if (node.id === activeUserId) {
          nodeButton.classList.add("active");
          nodeButton.setAttribute("aria-current", "true");
        }
        nodeButton.title = node.title ? `${node.title}\n原问题：${node.content}` : node.content;
        const label = document.createElement("span");
        label.className = "path-label";
        label.textContent = nodeLabel(node);
        nodeButton.appendChild(label);
        row.appendChild(nodeButton);

        if (pos.total > 1) {
          const branchBtn = document.createElement("button");
          branchBtn.type = "button";
          branchBtn.className = "path-branch-btn";
          branchBtn.dataset.branchId = node.id;
          const expanded = state.openBranchLevel === node.id;
          branchBtn.setAttribute("aria-expanded", expanded ? "true" : "false");
          branchBtn.setAttribute("aria-label", `第 ${pos.index} / ${pos.total} 个同级分支，展开或收起同级切换`);
          branchBtn.title = `同级第 ${pos.index} / ${pos.total} 个 · 点击${expanded ? "收起" : "展开"}切换`;
          const text = document.createElement("span");
          text.textContent = `${pos.index} / ${pos.total}`;
          branchBtn.appendChild(text);
          const caret = document.createElement("span");
          caret.className = "path-branch-caret";
          caret.setAttribute("aria-hidden", "true");
          caret.innerHTML = ICONS.chevronDown;
          branchBtn.appendChild(caret);
          row.appendChild(branchBtn);
        } else {
          const single = document.createElement("span");
          single.className = "path-single";
          single.title = "这一层没有其它同级分支";
          single.textContent = "1 / 1";
          row.appendChild(single);
        }

        const more = document.createElement("button");
        more.type = "button";
        more.className = "tree-more-btn";
        more.dataset.moreId = node.id;
        more.title = "重命名或删除";
        more.setAttribute("aria-label", `「${nodeLabel(node)}」的操作`);
        more.setAttribute("aria-haspopup", "menu");
        more.setAttribute("aria-expanded", state.menuNodeId === node.id ? "true" : "false");
        more.innerHTML = ICONS.more;
        more.disabled = state.busy;
        row.appendChild(more);
      }
      item.appendChild(row);

      if (state.openBranchLevel === node.id && siblings.length > 1) {
        const panel = document.createElement("div");
        panel.className = "sibling-panel";
        panel.dataset.branchPanelFor = node.id;
        const heading = document.createElement("div");
        heading.className = "sibling-heading";
        const titleSpan = document.createElement("span");
        titleSpan.textContent = "同级分支";
        const posSpan = document.createElement("span");
        posSpan.className = "sibling-position";
        posSpan.textContent = `当前 ${pos.index} / ${pos.total}`;
        heading.appendChild(titleSpan);
        heading.appendChild(posSpan);
        panel.appendChild(heading);
        const siblingList = document.createElement("div");
        siblingList.className = "sibling-list";
        siblings.forEach((sibling, siblingIndex) => {
          const siblingBtn = document.createElement("button");
          siblingBtn.type = "button";
          siblingBtn.className = "sibling-item";
          siblingBtn.dataset.siblingId = sibling.id;
          if (sibling.id === node.id) {
            siblingBtn.classList.add("active");
            siblingBtn.setAttribute("aria-current", "true");
          }
          siblingBtn.title = nodeLabel(sibling);
          const idx = document.createElement("span");
          idx.className = "sibling-index";
          idx.textContent = `${siblingIndex + 1} / ${siblings.length}`;
          const labelSpan = document.createElement("span");
          labelSpan.className = "sibling-label";
          const parts = splitSiblingLabel(nodeLabel(sibling));
          const headSpan = document.createElement("span");
          headSpan.className = "sibling-label-head";
          headSpan.textContent = parts.head;
          labelSpan.appendChild(headSpan);
          if (parts.tail) {
            const tailSpan = document.createElement("span");
            tailSpan.className = "sibling-label-tail";
            tailSpan.textContent = parts.tail;
            labelSpan.appendChild(tailSpan);
          }
          siblingBtn.appendChild(idx);
          siblingBtn.appendChild(labelSpan);
          siblingList.appendChild(siblingBtn);
        });
        panel.appendChild(siblingList);
        item.appendChild(panel);
      }
      list.appendChild(item);
    });

    container.appendChild(list);
    if (state.pending) {
      const pending = document.createElement("div");
      pending.className = "path-pending";
      const dot = document.createElement("span");
      dot.className = "path-pending-dot";
      dot.setAttribute("aria-hidden", "true");
      const text = document.createElement("span");
      text.textContent = `正在生成：${snippet(state.pending.text, 26)}`;
      pending.appendChild(dot);
      pending.appendChild(text);
      container.appendChild(pending);
    }
  }

  // ------------------------------------------------------------------
  // 全图面板：横向树、缩放、拖动
  // ------------------------------------------------------------------

  function buildFullMapDisplayTree() {
    const { children, rootUsers } = buildUserChildren();
    const buildUser = (node, suppressFold = false) => {
      const entry = { id: node.id, kind: "user", node, children: [], depth: 0, x: 0, y: 0 };
      const kids = children.get(node.id) || [];
      if (suppressFold && kids.length === 1) {
        entry.children.push(buildUser(kids[0], true));
        return entry;
      }
      if (state.foldLongChains && kids.length === 1) {
        const chain = collectUnaryChain(kids[0], children);
        const hidden = chain.slice(0, -1);
        if (hidden.length >= CHAIN_FOLD_MIN_HIDDEN) {
          const key = hidden[0].id;
          if (state.expandedChains.has(key)) {
            // 只接上链条起点；suppressFold 会一路串起后续节点，避免重复添加。
            entry.children.push(buildUser(chain[0], true));
            return entry;
          }
          const summary = {
            id: `summary:${key}`,
            kind: "summary",
            key,
            hidden,
            children: [],
            depth: 0,
            x: 0,
            y: 0,
          };
          summary.children.push(buildUser(chain[chain.length - 1], false));
          entry.children.push(summary);
          return entry;
        }
      }
      for (const kid of kids) entry.children.push(buildUser(kid, false));
      return entry;
    };
    return rootUsers.map((node) => buildUser(node, false));
  }

  function layoutFullMapTree(roots) {
    const flat = [];
    let leafCursor = 0;
    let maxDepth = 0;
    const measure = (entry, depth) => {
      entry.depth = depth;
      entry.x = FULL_MAP_PAD + depth * (FULL_MAP_NODE_W + FULL_MAP_H_GAP);
      if (depth > maxDepth) maxDepth = depth;
      flat.push(entry);
      if (!entry.children.length) {
        entry.y = FULL_MAP_PAD + leafCursor * (FULL_MAP_NODE_H + FULL_MAP_V_GAP);
        leafCursor += 1;
      } else {
        entry.children.forEach((child) => {
          child.parent = entry;
          measure(child, depth + 1);
        });
        const first = entry.children[0];
        const last = entry.children[entry.children.length - 1];
        entry.y = (first.y + last.y) / 2;
      }
    };
    roots.forEach((root) => measure(root, 0));
    const width = FULL_MAP_PAD * 2 + (maxDepth + 1) * FULL_MAP_NODE_W + maxDepth * FULL_MAP_H_GAP;
    const height =
      FULL_MAP_PAD * 2 + Math.max(0, leafCursor * (FULL_MAP_NODE_H + FULL_MAP_V_GAP) - FULL_MAP_V_GAP);
    return { flat, width, height, byId: new Map(flat.map((entry) => [entry.id, entry])) };
  }

  function renderFullMap() {
    if (!state.fullMapOpen) return;
    const questionCount = state.nodes.filter((node) => node.role === "user").length;
    const { children: userChildren, rootUsers } = buildUserChildren();
    let branchCount = 0;
    userChildren.forEach((kids) => {
      if (kids.length > 1) branchCount += 1;
    });
    refs.fullMapTitle.textContent = state.tree && state.tree.title ? state.tree.title : "未命名对话树";
    refs.fullMapSubtitle.textContent = `${questionCount} 个问题 · ${branchCount} 个分叉点 · 当前路径 ${currentPathUsers().length} 层`;
    refs.fullMapFoldBtn.disabled = !state.nodes.length || state.busy;
    refs.fullMapFoldBtn.setAttribute("aria-pressed", state.foldLongChains ? "true" : "false");
    refs.fullMapFoldBtn.title = state.foldLongChains
      ? "已开启：连续的单链会收成可展开的摘要；点击关闭"
      : "把连续只有一个孩子的问题收成可展开的摘要，让长链更紧凑";

    const roots = buildFullMapDisplayTree();
    const layout = layoutFullMapTree(roots);
    state.fullMapLayout = layout;
    const { flat, width, height } = layout;

    refs.fullMapStage.style.width = `${width}px`;
    refs.fullMapStage.style.height = `${height}px`;
    refs.fullMapLinks.setAttribute("viewBox", `0 0 ${width} ${height}`);
    refs.fullMapLinks.setAttribute("width", String(width));
    refs.fullMapLinks.setAttribute("height", String(height));

    const pathUsers = currentPathUsers();
    const onPathIds = new Set(pathUsers.map((node) => node.id));
    const activeUserId = pathUsers.length ? pathUsers[pathUsers.length - 1].id : null;
    const positions = buildBranchPositions(userChildren, rootUsers);

    let linkMarkup = "";
    for (const entry of flat) {
      if (!entry.parent) continue;
      const parent = entry.parent;
      const x1 = parent.x + FULL_MAP_NODE_W;
      const y1 = parent.y + FULL_MAP_NODE_H / 2;
      const x2 = entry.x;
      const y2 = entry.y + FULL_MAP_NODE_H / 2;
      const bend = Math.max(28, (x2 - x1) * 0.5);
      const onPathEdge =
        entry.kind === "user" &&
        parent.kind === "user" &&
        onPathIds.has(entry.id) &&
        onPathIds.has(parent.id);
      linkMarkup += `<path d="M ${x1} ${y1} C ${x1 + bend} ${y1}, ${x2 - bend} ${y2}, ${x2} ${y2}"${
        onPathEdge ? ' class="on-path"' : ""
      } />`;
    }
    refs.fullMapLinks.innerHTML = linkMarkup;

    const fragment = document.createDocumentFragment();
    for (const entry of flat) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "full-map-node";
      button.dataset.fullNodeId = entry.id;
      button.style.left = `${entry.x}px`;
      button.style.top = `${entry.y}px`;
      button.style.width = `${FULL_MAP_NODE_W}px`;
      button.style.height = `${FULL_MAP_NODE_H}px`;
      const meta = document.createElement("span");
      meta.className = "full-node-meta";
      const level = document.createElement("span");
      level.className = "full-node-level";
      const label = document.createElement("span");
      label.className = "full-node-label";
      const branch = document.createElement("span");
      branch.className = "full-node-branch";

      if (entry.kind === "summary") {
        button.classList.add("summary-node");
        button.dataset.chainKey = entry.key;
        button.title = `${entry.hidden.map(nodeLabel).join(" → ")}\n点击展开这串中间问题`;
        level.textContent = "折叠长链";
        branch.textContent = `${entry.hidden.length} 问`;
        label.textContent = `⋯ 中间 ${entry.hidden.length} 个问题 · 点击展开`;
        meta.appendChild(level);
        meta.appendChild(branch);
        button.appendChild(meta);
        button.appendChild(label);
      } else {
        const node = entry.node;
        button.dataset.nodeId = node.id;
        if (onPathIds.has(node.id)) button.classList.add("on-path");
        if (node.id === activeUserId) button.classList.add("active");
        const pos = positions.get(node.id) || { index: 1, total: 1 };
        const fullLabel = nodeLabel(node);
        button.title = `${fullLabel}\n第 ${entry.depth + 1} 层 · 同级第 ${pos.index} / ${pos.total} 个`;
        button.setAttribute(
          "aria-label",
          `${fullLabel}，第 ${entry.depth + 1} 层，同级第 ${pos.index} / ${pos.total} 个${
            node.id === activeUserId ? "，当前分支" : ""
          }`
        );
        level.textContent = `第 ${entry.depth + 1} 层`;
        branch.textContent = `${pos.index} / ${pos.total}`;
        if (pos.total <= 1) branch.classList.add("is-single");
        label.textContent = fullLabel;
        meta.appendChild(level);
        meta.appendChild(branch);
        button.appendChild(meta);
        button.appendChild(label);
      }
      fragment.appendChild(button);
    }
    refs.fullMapNodes.replaceChildren(fragment);
    applyFullMapTransform();
  }

  function clampFullMapView() {
    const layout = state.fullMapLayout;
    if (!layout) return;
    const vw = refs.fullMapViewport.clientWidth;
    const vh = refs.fullMapViewport.clientHeight;
    if (!vw || !vh) return;
    const view = state.fullMapView;
    const scaledW = layout.width * view.scale;
    const scaledH = layout.height * view.scale;
    const margin = 56;
    const minX = Math.min(margin, vw - scaledW - margin);
    const maxX = vw - margin;
    const minY = Math.min(margin, vh - scaledH - margin);
    const maxY = vh - margin;
    view.x = Math.min(maxX, Math.max(minX, view.x));
    view.y = Math.min(maxY, Math.max(minY, view.y));
  }

  function applyFullMapTransform() {
    if (!refs.fullMapStage) return;
    const view = state.fullMapView;
    refs.fullMapStage.style.transform = `translate(${view.x}px, ${view.y}px) scale(${view.scale})`;
    if (refs.fullMapZoomLabel) refs.fullMapZoomLabel.textContent = `${Math.round(view.scale * 100)}%`;
  }

  function fitFullMap({ minScale = FULL_MAP_MIN_SCALE, focusEntryId = null } = {}) {
    const layout = state.fullMapLayout;
    if (!state.fullMapOpen || !layout) return;
    const vw = refs.fullMapViewport.clientWidth;
    const vh = refs.fullMapViewport.clientHeight;
    if (!vw || !vh) return;
    const padding = 34;
    const availableW = Math.max(1, vw - padding * 2);
    const availableH = Math.max(1, vh - padding * 2);
    const fitScale = Math.min(availableW / layout.width, availableH / layout.height, 1);
    const scale = Math.max(minScale, fitScale);
    const focusEntry = focusEntryId ? layout.byId.get(focusEntryId) : null;
    state.fullMapView.scale = scale;
    if (focusEntry && scale > fitScale + 1e-6) {
      // 树太大、完全适应窗口会小到看不清时，打开先保持可读比例，并定位到当前分支。
      state.fullMapView.x = vw / 2 - (focusEntry.x + FULL_MAP_NODE_W / 2) * scale;
      state.fullMapView.y = vh / 2 - (focusEntry.y + FULL_MAP_NODE_H / 2) * scale;
    } else {
      state.fullMapView.x = (vw - layout.width * scale) / 2;
      state.fullMapView.y = (vh - layout.height * scale) / 2;
    }
    clampFullMapView();
    applyFullMapTransform();
  }

  function zoomFullMapAt(factor, anchorX, anchorY) {
    const view = state.fullMapView;
    const oldScale = view.scale;
    const nextScale = Math.min(FULL_MAP_MAX_SCALE, Math.max(FULL_MAP_MIN_SCALE, oldScale * factor));
    if (Math.abs(nextScale - oldScale) < 1e-6) return;
    const ax = anchorX ?? refs.fullMapViewport.clientWidth / 2;
    const ay = anchorY ?? refs.fullMapViewport.clientHeight / 2;
    const worldX = (ax - view.x) / oldScale;
    const worldY = (ay - view.y) / oldScale;
    view.scale = nextScale;
    view.x = ax - worldX * nextScale;
    view.y = ay - worldY * nextScale;
    clampFullMapView();
    applyFullMapTransform();
  }

  function panFullMapBy(dx, dy) {
    state.fullMapView.x += dx;
    state.fullMapView.y += dy;
    clampFullMapView();
    applyFullMapTransform();
  }

  function ensureFullMapEntryVisible(entryId) {
    const entry = state.fullMapLayout && state.fullMapLayout.byId.get(entryId);
    if (!entry) return;
    const view = state.fullMapView;
    const vw = refs.fullMapViewport.clientWidth;
    const vh = refs.fullMapViewport.clientHeight;
    const margin = 48;
    const left = view.x + entry.x * view.scale;
    const top = view.y + entry.y * view.scale;
    const width = FULL_MAP_NODE_W * view.scale;
    const height = FULL_MAP_NODE_H * view.scale;
    let dx = 0;
    let dy = 0;
    if (left < margin) dx = margin - left;
    else if (left + width > vw - margin) dx = vw - margin - (left + width);
    if (top < margin) dy = margin - top;
    else if (top + height > vh - margin) dy = vh - margin - (top + height);
    if (dx || dy) panFullMapBy(dx, dy);
  }

  function fullMapNodeElement(entryId) {
    return Array.from(refs.fullMapNodes.children).find((el) => el.dataset.fullNodeId === entryId) || null;
  }

  function expandFullMapChain(key) {
    if (!key || state.busy) return;
    const summaryEntry = state.fullMapLayout && state.fullMapLayout.byId.get(`summary:${key}`);
    const endpointId =
      summaryEntry && summaryEntry.children.length ? summaryEntry.children[0].id : null;
    state.expandedChains.add(key);
    persistTreeUiState();
    renderFullMap();
    if (endpointId) {
      ensureFullMapEntryVisible(endpointId);
      const endpointButton = fullMapNodeElement(endpointId);
      if (endpointButton) endpointButton.focus({ preventScroll: true });
    } else {
      refs.fullMapViewport.focus({ preventScroll: true });
    }
  }

  function openFullMap() {
    if (state.busy) {
      showToast("正在生成回答，等这条写完再查看全图。", "info");
      return;
    }
    if (!state.treeId || !state.nodes.length) return;
    closeNodeMenu();
    closeSidebar();
    state.fullMapReturnFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    state.fullMapOpen = true;
    revealActiveChainInFold();
    refs.fullMap.hidden = false;
    document.body.classList.add("full-map-open");
    renderFullMap();
    const activeUser = currentPathUsers().slice(-1)[0];
    fitFullMap({ minScale: FULL_MAP_OPEN_MIN_SCALE, focusEntryId: activeUser ? activeUser.id : null });
    refs.fullMapCloseBtn.focus({ preventScroll: true });
  }

  function closeFullMap({ restoreFocus = true } = {}) {
    if (!state.fullMapOpen) return;
    state.fullMapOpen = false;
    state.fullMapDrag = null;
    refs.fullMap.hidden = true;
    document.body.classList.remove("full-map-open");
    refs.fullMapViewport.classList.remove("is-dragging");
    if (restoreFocus) {
      const target = state.fullMapReturnFocus;
      if (target && document.contains(target) && !target.disabled) target.focus({ preventScroll: true });
      else if (refs.openFullMapBtn && !refs.openFullMapBtn.disabled) refs.openFullMapBtn.focus({ preventScroll: true });
    } else if (document.activeElement instanceof HTMLElement && refs.fullMap.contains(document.activeElement)) {
      document.activeElement.blur();
    }
    state.fullMapReturnFocus = null;
  }

  function onFullMapPointerDown(event) {
    if (!state.fullMapOpen) return;
    if (event.pointerType === "mouse" && event.button !== 0) return;
    state.fullMapDrag = {
      pointerId: event.pointerId,
      startX: event.clientX,
      startY: event.clientY,
      originX: state.fullMapView.x,
      originY: state.fullMapView.y,
      moved: false,
    };
  }

  function onFullMapPointerMove(event) {
    const drag = state.fullMapDrag;
    if (!drag || event.pointerId !== drag.pointerId) return;
    const dx = event.clientX - drag.startX;
    const dy = event.clientY - drag.startY;
    if (!drag.moved) {
      if (Math.hypot(dx, dy) < 4) return;
      drag.moved = true;
      refs.fullMapViewport.classList.add("is-dragging");
      try {
        refs.fullMapViewport.setPointerCapture(event.pointerId);
      } catch (_err) {
        // 某些自动化环境不支持 pointer capture；window 上的监听仍然有效。
      }
    }
    if (event.cancelable) event.preventDefault();
    state.fullMapView.x = drag.originX + dx;
    state.fullMapView.y = drag.originY + dy;
    clampFullMapView();
    applyFullMapTransform();
  }

  function onFullMapPointerUp(event) {
    const drag = state.fullMapDrag;
    if (!drag || (event && event.pointerId !== drag.pointerId)) return;
    state.fullMapDrag = null;
    refs.fullMapViewport.classList.remove("is-dragging");
    if (drag.moved) {
      state.fullMapSuppressClick = true;
      window.setTimeout(() => {
        state.fullMapSuppressClick = false;
      }, 0);
    }
    try {
      if (event && refs.fullMapViewport.hasPointerCapture(event.pointerId)) {
        refs.fullMapViewport.releasePointerCapture(event.pointerId);
      }
    } catch (_err) {
      // 忽略已经释放的 pointer capture。
    }
  }

  function onFullMapWheel(event) {
    if (!state.fullMapOpen) return;
    event.preventDefault();
    const rect = refs.fullMapViewport.getBoundingClientRect();
    const delta = event.deltaMode === 1 ? event.deltaY * 16 : event.deltaY;
    const factor = Math.exp(-delta * 0.0015);
    zoomFullMapAt(factor, event.clientX - rect.left, event.clientY - rect.top);
  }

  function onFullMapViewportKeydown(event) {
    if (!state.fullMapOpen) return;
    const step = 64;
    if (event.key === "+" || event.key === "=") {
      event.preventDefault();
      zoomFullMapAt(1.2);
    } else if (event.key === "-" || event.key === "_") {
      event.preventDefault();
      zoomFullMapAt(1 / 1.2);
    } else if (event.key === "0") {
      event.preventDefault();
      fitFullMap();
    } else if (event.key === "ArrowLeft") {
      event.preventDefault();
      panFullMapBy(step, 0);
    } else if (event.key === "ArrowRight") {
      event.preventDefault();
      panFullMapBy(-step, 0);
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      panFullMapBy(0, step);
    } else if (event.key === "ArrowDown") {
      event.preventDefault();
      panFullMapBy(0, -step);
    }
  }

  function onFullMapClick(event) {
    if (!state.fullMapOpen) return;
    if (state.fullMapSuppressClick) {
      state.fullMapSuppressClick = false;
      return;
    }
    const summary = event.target.closest(".summary-node");
    if (summary) {
      expandFullMapChain(summary.dataset.chainKey);
      return;
    }
    const nodeButton = event.target.closest(".full-map-node[data-node-id]");
    if (!nodeButton) return;
    const userId = nodeButton.dataset.nodeId;
    closeFullMap({ restoreFocus: false });
    navigateToUserNode(userId);
  }

  function navigateToUserNode(userId) {
    if (state.busy) {
      showToast("正在生成回答，等这条写完再切换分支。", "info");
      return;
    }
    const user = state.byNode.get(userId);
    if (!user || user.role !== "user") return;
    if (state.editingNodeId) {
      state.editingNodeId = null;
      state.renameDraft = "";
    }
    state.openBranchLevel = null;
    const answer = lastAssistantOf(userId);
    state.currentId = answer ? answer.id : userId;
    state.replyTargetId = null;
    renderAll();
    scrollToBottom();
    closeSidebar();
  }

  // ------------------------------------------------------------------
  // 上下文压缩：摘要检查点、查看与恢复
  // ------------------------------------------------------------------

  function contextTargetId() {
    if (state.replyTargetId && state.byNode.has(state.replyTargetId)) return state.replyTargetId;
    return state.currentId && state.byNode.has(state.currentId) ? state.currentId : null;
  }

  function activeCheckpointForPath(path) {
    const positions = new Map(path.map((node, index) => [node.id, index]));
    let best = null;
    let bestPosition = -1;
    for (const checkpoint of state.checkpoints) {
      const position = positions.get(checkpoint.anchor_node_id);
      if (position !== undefined && position > bestPosition) {
        best = checkpoint;
        bestPosition = position;
      }
    }
    return best;
  }

  function formatContextPercent(percent) {
    if (!Number.isFinite(percent) || percent <= 0) return "0%";
    if (percent >= 100) return `${percent >= 999 ? "999+" : Math.round(percent)}%`;
    if (percent >= 10) return `${Math.round(percent)}%`;
    return `${percent.toFixed(1)}%`;
  }

  function contextMonitorInfo() {
    const targetId = contextTargetId();
    const path = targetId ? pathTo(targetId) : [];
    const turns = path.filter((node) => node.role === "user").length;
    const active = activeCheckpointForPath(path);
    const settings = state.settings || {};
    const threshold = Math.max(1, Number(settings.compress_threshold) || DEFAULT_COMPRESS_THRESHOLD);
    const keep = Math.max(1, Number(settings.compress_keep_recent) || DEFAULT_COMPRESS_KEEP_RECENT);
    const targetNode = targetId ? state.byNode.get(targetId) : null;
    const tokens = targetNode && Number(targetNode.prompt_tokens) > 0 ? Number(targetNode.prompt_tokens) : 0;
    const percent = tokens > 0 ? (tokens / threshold) * 100 : 0;
    const stale = Boolean(
      active &&
        targetNode &&
        typeof active.created_at === "string" &&
        typeof targetNode.created_at === "string" &&
        active.created_at > targetNode.created_at
    );
    const history = [];
    let turnNo = 0;
    for (const node of path) {
      if (node.role === "user") {
        turnNo += 1;
        continue;
      }
      const value = Number(node.prompt_tokens);
      if (value > 0) {
        history.push({
          turn: turnNo,
          tokens: value,
          model: node.model || "",
          searched: Boolean(node.search_meta && node.search_meta.used),
        });
      }
    }
    return {
      targetId,
      path,
      turns,
      active,
      threshold,
      keep,
      targetNode,
      tokens,
      percent,
      stale,
      history,
      recent: history.slice(-8),
      auto: Boolean(settings.auto_compress),
    };
  }

  function renderContextBar() {
    if (!refs.contextBar) return;
    const info = contextMonitorInfo();
    const { targetId, path, turns, active, threshold, keep, tokens, percent, stale } = info;
    if (!state.treeId || !targetId || !path.length) {
      refs.contextBar.hidden = true;
      if (state.monitorOpen) closeContextMonitor({ restoreFocus: false });
      return;
    }
    const settings = state.settings || {};
    const ready = Boolean(settings.api_key_set);
    const busy = state.busy || Boolean(state.contextBusy);
    const isReplyTarget = Boolean(state.replyTargetId && state.replyTargetId === targetId);
    const branchLabel = isReplyTarget ? "分叉目标" : "当前分支";

    refs.contextBar.hidden = false;
    refs.contextBar.classList.toggle("is-compressed", Boolean(active));
    let text = "";
    if (state.contextBusy === "compressing") {
      text = "正在生成摘要检查点…";
    } else if (state.contextBusy === "restoring") {
      text = "正在恢复原文…";
    } else if (active) {
      const recentTurns = Math.max(0, turns - active.summarized_turns);
      text = `${branchLabel}已压缩：前 ${active.summarized_turns} 轮存为摘要，后面 ${recentTurns} 轮保留原文`;
    } else {
      const tokenText = tokens ? ` · 最近一次输入约 ${tokens.toLocaleString("zh-CN")} tokens` : "";
      text = `${isReplyTarget ? "分叉目标" : "上下文"}：完整原文 · ${turns} 轮问答${tokenText}`;
    }
    refs.contextText.textContent = text;
    refs.contextText.title =
      text +
      (settings.auto_compress
        ? `\n自动压缩已开启：阈值 ${threshold.toLocaleString("zh-CN")} tokens，保留最近 ${keep} 轮原文`
        : "");
    if (tokens > 0) {
      refs.contextMeter.hidden = false;
      refs.contextMeterFill.style.width = `${Math.min(100, Math.max(0, percent))}%`;
      refs.contextMeter.classList.toggle("is-stale", stale);
      if (stale) {
        refs.contextMeterLabel.textContent = "待更新";
        refs.contextMeter.classList.remove("is-warning", "is-danger");
        refs.contextMeter.title = "摘要检查点创建于上一轮之后；发送下一条消息后会更新压缩后的实际输入 tokens。";
      } else {
        refs.contextMeterLabel.textContent = formatContextPercent(percent);
        refs.contextMeter.classList.toggle("is-warning", percent >= 80 && percent < 100);
        refs.contextMeter.classList.toggle("is-danger", percent >= 100);
        refs.contextMeter.title = `上次输入 ${tokens.toLocaleString("zh-CN")} tokens / 自动压缩阈值 ${threshold.toLocaleString("zh-CN")} tokens（${formatContextPercent(percent)}）`;
      }
    } else {
      refs.contextMeter.hidden = true;
      refs.contextMeter.classList.remove("is-warning", "is-danger", "is-stale");
    }

    refs.contextViewBtn.hidden = !active;
    refs.contextRestoreBtn.hidden = !active;
    refs.contextViewBtn.disabled = busy;
    refs.contextRestoreBtn.disabled = busy;

    const compressBtn = refs.contextCompressBtn;
    compressBtn.hidden = false;
    compressBtn.textContent = active ? "重新压缩" : "压缩当前上下文";
    let disabledReason = "";
    if (state.busy) disabledReason = "正在生成回答，等这条写完再压缩。";
    else if (state.contextBusy) disabledReason = state.contextBusy === "compressing" ? "正在生成摘要…" : "正在恢复原文…";
    else if (!ready) disabledReason = "先在设置里配置 API Key。";
    else if (turns <= keep) disabledReason = `至少需要 ${keep + 1} 轮问答才能压缩（当前 ${turns} 轮，保留最近 ${keep} 轮原文）。`;
    compressBtn.disabled = Boolean(disabledReason);
    compressBtn.title =
      disabledReason ||
      `把较早的 ${Math.max(0, turns - keep)} 轮问答生成摘要检查点，保留最近 ${keep} 轮原文；只改变之后发送给模型的上下文，原始问答不变。`;
    if (state.monitorOpen) renderContextMonitor();
  }

  async function compressCurrentContext() {
    if (state.busy || state.contextBusy) return;
    const targetId = contextTargetId();
    if (!targetId) return;
    state.contextBusy = "compressing";
    renderContextBar();
    try {
      const result = await api("/api/context/compress", {
        method: "POST",
        body: JSON.stringify({ parent_id: targetId }),
      });
      applyTree(result.tree);
      upsertTreeSummary(result.tree);
      state.contextBusy = null;
      renderAll();
      const cp = result.checkpoint || {};
      showToast(
        `已把较早的 ${cp.summarized_turns ?? "若干"} 轮问答压缩成摘要检查点，保留后面 ${cp.kept_recent ?? "若干"} 轮原文。`,
        "success",
        4800
      );
      refreshTrees()
        .then(() => {
          if (!state.busy) renderTreeSelect();
        })
        .catch(() => {});
    } catch (err) {
      state.contextBusy = null;
      renderAll();
      showToast(err.message || "压缩失败，请重试。", "error", 8500);
      if (err.status === 400 && /API Key/.test(err.message)) openSettings();
    }
  }

  async function restoreCurrentContext() {
    if (state.busy || state.contextBusy) return;
    const targetId = contextTargetId();
    if (!targetId) return;
    const path = pathTo(targetId);
    if (!activeCheckpointForPath(path)) return;
    const confirmed = window.confirm(
      "恢复完整原文？\n\n" +
        "这会移除当前分支路径上的摘要检查点，之后发送会重新带上完整原文。\n" +
        "从这些检查点分出的其它分支也会一起回到原文；原始问答不会被改写或删除。"
    );
    if (!confirmed) return;
    state.contextBusy = "restoring";
    renderContextBar();
    refs.summaryRestoreBtn.disabled = true;
    try {
      const result = await api("/api/context/restore", {
        method: "POST",
        body: JSON.stringify({ parent_id: targetId }),
      });
      applyTree(result.tree);
      upsertTreeSummary(result.tree);
      state.contextBusy = null;
      if (state.summaryOpen) closeSummaryModal({ restoreFocus: false });
      renderAll();
      showToast(
        result.removed ? `已恢复原文，移除了 ${result.removed} 个摘要检查点。` : "当前分支已经使用完整原文。",
        "success",
        4200
      );
      refreshTrees()
        .then(() => {
          if (!state.busy) renderTreeSelect();
        })
        .catch(() => {});
    } catch (err) {
      state.contextBusy = null;
      renderContextBar();
      refs.summaryRestoreBtn.disabled = state.busy || Boolean(state.contextBusy);
      showToast(err.message || "恢复原文失败，请重试。", "error", 8500);
    }
  }

  function closeContextMonitor({ restoreFocus = true } = {}) {
    if (!state.monitorOpen) return;
    state.monitorOpen = false;
    refs.contextMonitorModal.hidden = true;
    if (restoreFocus) {
      const target = state.monitorReturnFocus;
      if (target && document.contains(target) && !target.disabled) target.focus({ preventScroll: true });
      else if (!refs.contextMonitorBtn.hidden && !refs.contextMonitorBtn.disabled) {
        refs.contextMonitorBtn.focus({ preventScroll: true });
      } else refs.composerInput.focus();
    } else if (document.activeElement instanceof HTMLElement && refs.contextMonitorModal.contains(document.activeElement)) {
      document.activeElement.blur();
    }
    state.monitorReturnFocus = null;
  }

  function renderContextMonitor() {
    if (!state.monitorOpen) return;
    const info = contextMonitorInfo();
    if (!state.treeId || !info.targetId || !info.path.length) {
      closeContextMonitor({ restoreFocus: false });
      return;
    }
    const body = refs.contextMonitorBody;
    body.replaceChildren();
    const make = (tag, className, text) => {
      const element = document.createElement(tag);
      if (className) element.className = className;
      if (text !== undefined) element.textContent = text;
      return element;
    };
    const over = info.tokens > 0 && !info.stale && info.tokens >= info.threshold;
    const warning = info.tokens > 0 && !info.stale && !over && info.percent >= 80;

    const status = make("div", `monitor-status${over ? " danger" : warning ? " warning" : ""}`);
    if (!info.tokens) {
      status.textContent = "暂无接口用量数据：发出第一条消息后，这里会显示实际 prompt_tokens。";
    } else if (info.stale) {
      status.textContent = "摘要检查点创建于上一轮之后；发送下一条消息后会更新压缩后的实际输入 tokens。";
    } else if (over) {
      status.textContent = info.auto
        ? "已达到自动压缩阈值，下一次发送前会自动压缩较早部分。"
        : "已超过自动压缩阈值；自动压缩未开启，建议手动压缩较早部分。";
    } else {
      status.textContent = `上次输入 ${info.tokens.toLocaleString("zh-CN")} tokens，占阈值 ${formatContextPercent(
        info.percent
      )}；距离自动压缩阈值还有 ${(info.threshold - info.tokens).toLocaleString("zh-CN")} tokens。`;
    }
    body.appendChild(status);

    const progress = make("div", "monitor-progress");
    const fill = make("div", `monitor-progress-fill${over ? " danger" : warning ? " warning" : ""}`);
    fill.style.width = `${Math.min(100, Math.max(0, info.percent))}%`;
    progress.appendChild(fill);
    body.appendChild(progress);

    const stats = make("div", "monitor-stats");
    const addStat = (label, value, sub = "") => {
      const box = make("div", "monitor-stat");
      box.appendChild(make("div", "monitor-stat-label", label));
      box.appendChild(make("div", "monitor-stat-value", value));
      if (sub) box.appendChild(make("div", "monitor-stat-sub", sub));
      stats.appendChild(box);
    };
    addStat(
      info.stale ? "上次输入（压缩前）" : "上次输入",
      info.tokens ? `${info.tokens.toLocaleString("zh-CN")} tokens` : "暂无",
      info.stale ? "发送下一条消息后更新" : info.tokens ? "来自上一轮接口 usage" : "等待首轮回答"
    );
    addStat("自动压缩阈值", `${info.threshold.toLocaleString("zh-CN")} tokens`, `保留最近 ${info.keep} 轮原文`);
    addStat(
      "使用率",
      info.tokens && !info.stale ? formatContextPercent(info.percent) : info.stale ? "待更新" : "—",
      info.stale
        ? `压缩前记录为 ${info.tokens.toLocaleString("zh-CN")} tokens`
        : over
        ? `超出 ${(info.tokens - info.threshold).toLocaleString("zh-CN")} tokens`
        : info.tokens
          ? `还剩 ${(info.threshold - info.tokens).toLocaleString("zh-CN")} tokens`
          : "等待首轮用量"
    );
    addStat(
      "当前路径",
      `${info.turns} 轮问答`,
      info.active ? `摘要覆盖前 ${info.active.summarized_turns} 轮` : "完整原文"
    );
    addStat("自动压缩", info.auto ? "已开启" : "已关闭", info.auto ? "达到阈值后发送前触发" : "可随时手动压缩");
    addStat(
      "保留原文",
      info.active ? `${Math.max(0, info.turns - info.active.summarized_turns)} 轮` : `${info.turns} 轮`,
      info.active ? `摘要覆盖前 ${info.active.summarized_turns} 轮` : "尚未压缩"
    );
    body.appendChild(stats);

    const trend = make("div", "monitor-section");
    trend.appendChild(make("div", "monitor-section-title", "最近几轮输入 tokens"));
    if (info.recent.length) {
      const list = make("div", "monitor-trend");
      const maxTokens = Math.max(...info.recent.map((item) => item.tokens));
      for (const item of info.recent) {
        const row = make("div", "monitor-trend-row");
        row.appendChild(make("span", "monitor-trend-label", `第 ${item.turn} 轮`));
        const track = make("div", "monitor-trend-track");
        const bar = make("div", "monitor-trend-bar");
        bar.style.width = `${Math.max(2, Math.round((item.tokens / maxTokens) * 100))}%`;
        track.appendChild(bar);
        row.appendChild(track);
        row.appendChild(make("span", "monitor-trend-value", item.tokens.toLocaleString("zh-CN")));
        list.appendChild(row);
      }
      trend.appendChild(list);
      trend.appendChild(
        make(
          "p",
          "monitor-note",
          info.stale
            ? "以上是压缩前的历史记录；发送下一条消息后会加入压缩后的实际用量。"
            : "数值是每一轮实际发送给模型的输入 tokens；新问题会让下一轮略有增加。"
        )
      );
      if (info.recent.some((item) => item.searched)) {
        trend.appendChild(
          make(
            "p",
            "monitor-note",
            "最近这些轮开启了联网搜索；prompt_tokens 还包含 DeepSeek 服务端当轮检索/打开网页注入的输入，检索量不同会让用量上下波动，并不代表历史消息丢失。"
          )
        );
      }
    } else {
      trend.appendChild(make("p", "monitor-empty", "还没有可用的 prompt_tokens 记录。"));
    }
    body.appendChild(trend);

    if (info.active) {
      body.appendChild(
        make(
          "div",
          "monitor-checkpoint-note",
          `当前生效检查点：前 ${info.active.summarized_turns} 轮已存为摘要，检查点之后保留 ${Math.max(
            0,
            info.turns - info.active.summarized_turns
          )} 轮原文。`
        )
      );
    }

    refs.contextMonitorViewBtn.hidden = !info.active;
    refs.contextMonitorViewBtn.disabled = state.busy || Boolean(state.contextBusy);
    refs.contextMonitorCompressBtn.textContent = info.active ? "重新压缩" : "压缩当前上下文";
    let disabledReason = "";
    if (state.busy) disabledReason = "正在生成回答，等这条写完再压缩。";
    else if (state.contextBusy) disabledReason = state.contextBusy === "compressing" ? "正在生成摘要…" : "正在恢复原文…";
    else if (!(state.settings && state.settings.api_key_set)) disabledReason = "先在设置里配置 API Key。";
    else if (info.turns <= info.keep) disabledReason = `至少需要 ${info.keep + 1} 轮问答才能压缩（当前 ${info.turns} 轮）。`;
    refs.contextMonitorCompressBtn.disabled = Boolean(disabledReason);
    refs.contextMonitorCompressBtn.title =
      disabledReason ||
      `把较早的 ${Math.max(0, info.turns - info.keep)} 轮问答生成摘要检查点，保留最近 ${info.keep} 轮原文。`;
    refs.contextMonitorCloseBtn.disabled = state.contextBusy === "restoring";
    refs.contextMonitorCloseFootBtn.disabled = state.contextBusy === "restoring";
  }

  function openContextMonitor() {
    const info = contextMonitorInfo();
    if (!state.treeId || !info.targetId) return;
    state.monitorReturnFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    state.monitorOpen = true;
    refs.contextMonitorModal.hidden = false;
    renderContextMonitor();
    refs.contextMonitorCloseBtn.focus({ preventScroll: true });
  }

  function closeSummaryModal({ restoreFocus = true } = {}) {
    if (!state.summaryOpen) return;
    state.summaryOpen = false;
    state.summaryCheckpointId = null;
    refs.summaryModal.hidden = true;
    if (restoreFocus) {
      const target = state.summaryReturnFocus;
      if (target && document.contains(target) && !target.disabled) target.focus({ preventScroll: true });
      else if (!refs.contextViewBtn.hidden && !refs.contextViewBtn.disabled) refs.contextViewBtn.focus({ preventScroll: true });
      else refs.composerInput.focus();
    } else if (document.activeElement instanceof HTMLElement && refs.summaryModal.contains(document.activeElement)) {
      document.activeElement.blur();
    }
    state.summaryReturnFocus = null;
  }

  function renderSummaryModal() {
    const checkpoint = state.checkpoints.find((item) => item.id === state.summaryCheckpointId);
    if (!checkpoint) {
      closeSummaryModal({ restoreFocus: false });
      return;
    }
    const targetId = contextTargetId();
    const path = targetId ? pathTo(targetId) : [];
    const turns = path.filter((node) => node.role === "user").length;
    const recentTurns = Math.max(0, turns - checkpoint.summarized_turns);
    refs.summaryTitle.textContent = `上下文摘要 · 前 ${checkpoint.summarized_turns} 轮`;
    refs.summarySubtitle.textContent = "这是一份只用于之后模型调用的检查点摘要，原始问答仍完整保留。";
    refs.summaryMeta.replaceChildren();
    const addChip = (label, gold = false) => {
      const chip = document.createElement("span");
      chip.className = `summary-chip${gold ? " gold" : ""}`;
      chip.textContent = label;
      refs.summaryMeta.appendChild(chip);
    };
    addChip(`覆盖较早的 ${checkpoint.summarized_turns} 轮问答`, true);
    addChip(`检查点之后保留 ${recentTurns} 轮原文`);
    if (checkpoint.model) addChip(`摘要模型：${checkpoint.model}`);
    if (Number(checkpoint.total_tokens) > 0) {
      addChip(`压缩调用 ${Number(checkpoint.total_tokens).toLocaleString("zh-CN")} tokens`);
    }
    refs.summaryContent.innerHTML = renderMarkdown(checkpoint.summary || "");
    hardenLinks(refs.summaryContent);
    refs.summaryRestoreBtn.disabled = state.busy || Boolean(state.contextBusy);
    refs.summaryCloseBtn.disabled = state.contextBusy === "restoring";
    refs.summaryCloseFootBtn.disabled = state.contextBusy === "restoring";
  }

  function openSummaryModal(checkpointId = null, returnFocus = null) {
    const targetId = contextTargetId();
    const path = targetId ? pathTo(targetId) : [];
    const active = activeCheckpointForPath(path);
    const checkpoint =
      (checkpointId && state.checkpoints.find((item) => item.id === checkpointId)) || active;
    if (!checkpoint) return;
    state.summaryOpen = true;
    state.summaryCheckpointId = checkpoint.id;
    state.summaryReturnFocus =
      returnFocus || (document.activeElement instanceof HTMLElement ? document.activeElement : null);
    refs.summaryModal.hidden = false;
    renderSummaryModal();
    refs.summaryCloseBtn.focus({ preventScroll: true });
  }

  function renderSettingsSummary() {
    const settings = state.settings;
    const ready = Boolean(settings && settings.api_key_set);
    refs.setupBanner.hidden = !settings ? true : ready;
    refs.modelDot.classList.toggle("ok", ready);
    if (!settings) {
      refs.modelChipText.textContent = "模型设置";
    } else {
      refs.modelChipText.textContent = `${settings.model} · ${ready ? "已就绪" : "未配置 Key"}`;
      refs.modelChip.title = ready
        ? `当前模型：${settings.model}${settings.api_key_source === "environment" ? "（API Key 来自环境变量）" : ""}`
        : "点击配置模型 API";
    }
  }

  // ------------------------------------------------------------------
  // 渲染：对话与输入区
  // ------------------------------------------------------------------

  function makeBranchHereButton(node, withSuggestions) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "branch-here-btn";
    button.innerHTML = ICONS.plus;
    button.appendChild(document.createTextNode(withSuggestions ? "从这里自己问" : "从这里另起一问"));
    button.title = withSuggestions
      ? "不想用建议时，可以从这条回答直接写下自己的追问，另开一枝"
      : "从这条回答再问一个新问题，另开一枝";
    button.disabled = state.busy;
    button.addEventListener("click", () => onBranchHere(node.id));
    return button;
  }

  function makeCopyAnswerButton(node) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "copy-answer-btn";
    button.dataset.copyNodeId = node.id;
    const icon = document.createElement("span");
    icon.className = "copy-answer-icon";
    icon.innerHTML = ICONS.copy;
    const label = document.createElement("span");
    label.className = "copy-answer-label";
    label.textContent = "复制";
    button.appendChild(icon);
    button.appendChild(label);
    button.title = "复制回答原文（Markdown，含 LaTeX 公式）";
    button.setAttribute("aria-label", "复制回答");
    let resetTimer = null;
    button.addEventListener("click", async () => {
      const copied = await copyTextToClipboard(String(node.content || ""));
      if (resetTimer) window.clearTimeout(resetTimer);
      if (copied) {
        icon.innerHTML = ICONS.check;
        label.textContent = "已复制";
        button.classList.add("is-copied");
        button.setAttribute("aria-label", "已复制回答");
        showToast("已复制回答（Markdown）", "success", 2200);
      } else {
        icon.innerHTML = ICONS.copy;
        label.textContent = "复制失败";
        button.classList.remove("is-copied");
        button.setAttribute("aria-label", "复制失败，请重试");
        showToast("复制失败，请检查浏览器剪贴板权限后重试。", "error", 5000);
      }
      resetTimer = window.setTimeout(() => {
        icon.innerHTML = ICONS.copy;
        label.textContent = "复制";
        button.classList.remove("is-copied");
        button.setAttribute("aria-label", "复制回答");
      }, 1800);
    });
    return button;
  }

  function makeAnswerActionTools(node, withSuggestions) {
    const tools = document.createElement("span");
    tools.className = "answer-actions-tools";
    tools.appendChild(makeCopyAnswerButton(node));
    tools.appendChild(makeBranchHereButton(node, withSuggestions));
    return tools;
  }

  function buildWebSearchBlock(meta) {
    const box = document.createElement("div");
    box.className = "web-search-result";
    const head = document.createElement("div");
    head.className = "web-search-head";
    const icon = document.createElement("span");
    icon.className = "web-search-icon";
    icon.innerHTML = ICONS.globe;
    const title = document.createElement("span");
    title.className = "web-search-title";
    const used = Boolean(meta.used);
    const sources = Array.isArray(meta.sources) ? meta.sources : [];
    title.textContent = used ? `已联网搜索 · ${sources.length} 个来源` : "已开启联网搜索 · 本次未触发搜索";
    if (Array.isArray(meta.queries) && meta.queries.length) {
      title.title = `搜索词：${meta.queries.join("；")}`;
    }
    head.appendChild(icon);
    head.appendChild(title);
    box.appendChild(head);
    if (used && sources.length) {
      const list = document.createElement("div");
      list.className = "web-source-list";
      for (const source of sources.slice(0, 8)) {
        if (!source || typeof source.url !== "string" || !/^https?:\/\//i.test(source.url)) continue;
        const link = document.createElement("a");
        link.className = "web-source-link";
        link.href = source.url;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        link.title = [source.title, source.site_name, source.snippet].filter(Boolean).join("\n");
        const label = document.createElement("span");
        label.className = "web-source-title";
        label.textContent = source.title || source.site_name || source.url;
        link.appendChild(label);
        if (source.site_name) {
          const site = document.createElement("span");
          site.className = "web-source-site";
          site.textContent = source.site_name;
          link.appendChild(site);
        }
        list.appendChild(link);
      }
      if (list.childElementCount) box.appendChild(list);
    }
    return box;
  }

  function buildAssistantMessage(node) {
    const wrapper = document.createElement("div");
    wrapper.className = "msg assistant";
    wrapper.dataset.nodeId = node.id;
    const isSource =
      state.replyTargetId === node.id || (state.pending && state.pending.parentId === node.id);
    if (isSource) wrapper.classList.add("is-branch-source");

    const avatar = document.createElement("div");
    avatar.className = "assistant-avatar";
    avatar.innerHTML = BRAND_SVG;
    wrapper.appendChild(avatar);

    const card = document.createElement("div");
    card.className = "assistant-card";
    const body = document.createElement("div");
    body.className = "md";
    body.innerHTML = renderMarkdown(node.content);
    hardenLinks(body);
    card.appendChild(body);
    if (node.search_meta && node.search_meta.requested) {
      card.appendChild(buildWebSearchBlock(node.search_meta));
    }

    const followUps = dedupeFollowUps(node.follow_ups);
    const actions = document.createElement("div");
    actions.className = "answer-actions";
    if (!followUps.length) actions.classList.add("answer-actions-quiet");

    if (followUps.length) {
      const head = document.createElement("div");
      head.className = "answer-actions-head";
      const label = document.createElement("span");
      label.className = "followups-label";
      label.innerHTML = ICONS.branchSmall;
      label.appendChild(document.createTextNode("顺着这里，另开一枝"));
      head.appendChild(label);
      head.appendChild(makeAnswerActionTools(node, true));
      actions.appendChild(head);

      const list = document.createElement("div");
      list.className = "followup-list";
      for (const text of followUps) {
        const chip = document.createElement("button");
        chip.type = "button";
        chip.className = "suggestion-chip";
        chip.innerHTML = ICONS.arrowUpRight;
        const chipText = document.createElement("span");
        chipText.innerHTML = renderInlineRichText(text);
        chip.appendChild(chipText);
        chip.title = "点击后，会把这个问题作为新分支，从这条回答继续追问";
        chip.disabled = state.busy;
        chip.addEventListener("click", () => onSuggestionClick(node.id, text));
        list.appendChild(chip);
      }
      actions.appendChild(list);
    } else {
      actions.appendChild(makeAnswerActionTools(node, false));
    }

    card.appendChild(actions);
    wrapper.appendChild(card);
    return wrapper;
  }

  function buildPendingMessage() {
    const fragment = document.createDocumentFragment();
    const userBubble = document.createElement("div");
    userBubble.className = "msg user";
    userBubble.innerHTML = renderPlainTextWithMath(state.pending.text);
    fragment.appendChild(userBubble);

    const wrapper = document.createElement("div");
    wrapper.className = "msg assistant pending-msg";
    const avatar = document.createElement("div");
    avatar.className = "assistant-avatar";
    avatar.innerHTML = BRAND_SVG;
    wrapper.appendChild(avatar);

    const card = document.createElement("div");
    card.className = "assistant-card pending-card";
    const typing = document.createElement("span");
    typing.className = "typing";
    typing.setAttribute("aria-hidden", "true");
    typing.innerHTML = "<i></i><i></i><i></i>";
    const label = document.createElement("span");
    label.className = "pending-text";
    label.textContent = "正在思考，答案只会写在这条分支上…";
    card.appendChild(typing);
    card.appendChild(label);
    wrapper.appendChild(card);
    fragment.appendChild(wrapper);
    return fragment;
  }

  function renderConversation() {
    const showConversation = Boolean(state.pending || state.currentId);
    refs.welcome.hidden = showConversation;
    refs.conversation.hidden = !showConversation;
    refs.conversation.replaceChildren();
    if (!showConversation) return;

    const path = state.pending ? pathTo(state.pending.parentId) : pathTo(state.currentId);
    for (const node of path) {
      if (node.role === "user") {
        const bubble = document.createElement("div");
        bubble.className = "msg user";
        bubble.innerHTML = renderPlainTextWithMath(node.content);
        refs.conversation.appendChild(bubble);
      } else {
        refs.conversation.appendChild(buildAssistantMessage(node));
      }
    }
    if (state.pending) refs.conversation.appendChild(buildPendingMessage());
  }

  function renderComposer() {
    const input = refs.composerInput;
    const busy = state.busy;
    const locked = busy || state.recording || state.voiceBusy || state.voiceStarting;
    refs.composer.classList.toggle("is-busy", busy);
    input.disabled = locked;
    refs.sendBtn.disabled = locked || !input.value.trim();

    const targetNode = state.replyTargetId ? state.byNode.get(state.replyTargetId) : null;
    if (targetNode && targetNode.role === "assistant") {
      refs.replyTarget.hidden = false;
      refs.replyTargetText.textContent = `将从这条回答分叉：${snippet(targetNode.content, 38)}`;
    } else {
      refs.replyTarget.hidden = true;
      refs.replyTargetText.textContent = "";
    }

    if (state.recording) {
      input.placeholder = "正在录音，点击麦克风停止并识别…";
    } else if (state.voiceBusy) {
      input.placeholder = "正在识别语音…";
    } else if (busy) {
      input.placeholder = "正在生成回答，请稍候…";
    } else if (targetNode) {
      input.placeholder = "从这条回答另开一个分支，写下你的问题…";
    } else if (!state.currentId && !state.treeId) {
      input.placeholder = "输入一个根问题，开始这棵树…";
    } else {
      input.placeholder = "沿着当前分支继续追问…";
    }
    autoResizeInput();
    updateCharCount();
    renderWebSearchStatus();
    updateVoiceButton();
    updateThinkingControls();
  }

  function webSearchMasterEnabled() {
    return !state.settings || state.settings.web_search_enabled !== false;
  }

  function voiceMasterEnabled() {
    return !state.settings || state.settings.voice_input_enabled !== false;
  }

  function webSearchAvailable() {
    return webSearchMasterEnabled() && (state.settings?.model || DEFAULT_MODEL) === "deepseek-flash";
  }

  function webSearchRequested() {
    return Boolean(state.webSearchEnabled && webSearchAvailable());
  }

  function renderWebSearchStatus() {
    if (!refs.webSearchBtn) return;
    const master = webSearchMasterEnabled();
    const available = webSearchAvailable();
    const active = webSearchRequested();
    refs.webSearchBtn.hidden = !master;
    refs.webSearchBtn.disabled =
      state.busy || state.recording || state.voiceBusy || state.voiceStarting || !available;
    refs.webSearchBtn.setAttribute("aria-pressed", active ? "true" : "false");
    refs.webSearchBtn.title = !master
      ? "联网搜索已在设置中关闭"
      : !available
        ? "DeepSeek 联网搜索仅支持 deepseek-flash 模型，请先在设置里切换"
        : active
          ? "DeepSeek 联网搜索已开启，点击关闭"
          : "开启 DeepSeek 联网搜索（仅 deepseek-flash）";
    refs.readonlyBadgeText.textContent = active ? "联网搜索已开启" : "只聊天，不碰工具";
    refs.readonlyBadge.title = active
      ? "本轮会向 DeepSeek 发送 deepseek_web_search 服务端工具，搜索在服务端完成"
      : "联网搜索关闭时不会发送任何工具";
    refs.sidebarFootNote.textContent = active ? "DeepSeek 联网搜索 · 服务端执行" : "纯聊天 · 不调用任何工具";
    refs.composerTip.textContent = active
      ? "联网搜索已开启 · Enter 发送 · Shift + Enter 换行"
      : "Enter 发送 · Shift + Enter 换行";
  }

  function updateVoiceButton() {
    if (!refs.voiceBtn) return;
    const master = voiceMasterEnabled();
    refs.voiceBtn.hidden = !master;
    refs.voiceBtn.disabled = state.busy || state.voiceBusy || state.voiceStarting;
    refs.voiceBtn.classList.toggle("is-recording", state.recording);
    refs.voiceBtn.setAttribute("aria-pressed", state.recording ? "true" : "false");
    let label = "语音";
    if (state.voiceStarting) {
      label = "打开麦克风…";
    } else if (state.voiceBusy) {
      label = "识别中…";
    } else if (state.recording) {
      const elapsed = Math.max(0, Math.floor((Date.now() - state.voiceStartedAt) / 1000));
      label = `停止 ${Math.floor(elapsed / 60)}:${String(elapsed % 60).padStart(2, "0")}`;
    }
    refs.voiceBtnText.textContent = label;
    refs.voiceBtn.title = state.recording
      ? "点击停止录音并转写"
      : state.voiceStarting
        ? "正在请求麦克风权限…"
        : state.voiceBusy
          ? "正在识别语音…"
          : "语音输入（DeepSeek ASR，最长 120 秒）";
  }

  function thinkingEnabled() {
    return !state.settings || state.settings.thinking_enabled !== false;
  }

  function thinkingEffort() {
    const effort = state.settings && state.settings.reasoning_effort;
    return UI_REASONING_EFFORTS.includes(effort) ? effort : DEFAULT_REASONING_EFFORT;
  }

  function updateThinkingControls() {
    if (!refs.thinkingBtn) return;
    const enabled = thinkingEnabled();
    const effort = thinkingEffort();
    const busy =
      state.busy ||
      state.recording ||
      state.voiceBusy ||
      state.voiceStarting ||
      state.thinkingSaving;
    refs.thinkingBtn.setAttribute("aria-pressed", enabled ? "true" : "false");
    refs.thinkingBtn.disabled = busy;
    refs.thinkingBtn.title = enabled ? `思考已开启（强度 ${effort}），点击关闭` : "思考已关闭，点击开启";
    refs.thinkingBtnText.textContent = enabled ? "思考" : "思考关";
    refs.thinkingEffortSelect.value = effort;
    refs.thinkingEffortSelect.disabled = !enabled || busy;
    refs.thinkingEffortSelect.title = enabled ? "思考强度：low / high / max" : "先开启思考再选择强度";
  }

  async function updateThinkingSettings(patch) {
    if (state.thinkingSaving) return;
    const previous = { thinking_enabled: thinkingEnabled(), reasoning_effort: thinkingEffort() };
    state.thinkingSaving = true;
    state.settings = { ...(state.settings || {}), ...patch };
    renderComposer();
    try {
      const result = await api("/api/settings", {
        method: "PUT",
        body: JSON.stringify(patch),
      });
      state.settings = result;
      state.thinkingSaving = false;
      renderComposer();
      if (Object.prototype.hasOwnProperty.call(patch, "thinking_enabled")) {
        showToast(patch.thinking_enabled ? "已开启思考。" : "已关闭思考。", "info", 2200);
      } else {
        showToast(`思考强度已设为 ${patch.reasoning_effort}。`, "info", 2200);
      }
    } catch (err) {
      state.thinkingSaving = false;
      state.settings = { ...(state.settings || {}), ...previous };
      renderComposer();
      showToast(err.message || "保存思考设置失败，请重试。", "error", 7000);
    }
  }

  function encodeWavSamples(samples, sampleRate) {
    const length = Math.min(samples.length, MAX_RECORD_SECONDS * sampleRate);
    const buffer = new ArrayBuffer(44 + length * 2);
    const view = new DataView(buffer);
    const writeString = (offset, text) => {
      for (let index = 0; index < text.length; index += 1) {
        view.setUint8(offset + index, text.charCodeAt(index));
      }
    };
    writeString(0, "RIFF");
    view.setUint32(4, 36 + length * 2, true);
    writeString(8, "WAVE");
    writeString(12, "fmt ");
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true);
    view.setUint16(22, 1, true);
    view.setUint32(24, sampleRate, true);
    view.setUint32(28, sampleRate * 2, true);
    view.setUint16(32, 2, true);
    view.setUint16(34, 16, true);
    writeString(36, "data");
    view.setUint32(40, length * 2, true);
    for (let index = 0; index < length; index += 1) {
      const sample = Math.max(-1, Math.min(1, samples[index] || 0));
      view.setInt16(44 + index * 2, sample < 0 ? sample * 0x8000 : sample * 0x7fff, true);
    }
    return new Blob([buffer], { type: "audio/wav" });
  }

  async function encodeWavMono16k(decoded) {
    const targetRate = VOICE_SAMPLE_RATE;
    if (typeof OfflineAudioContext === "undefined") {
      const supportedRates = [8000, 16000, 22050, 24000, 32000, 44100, 48000];
      if (!supportedRates.includes(decoded.sampleRate)) {
        throw new Error("当前浏览器不支持音频重采样，请换用新版 Chrome / Edge。");
      }
      const channels = Math.max(1, decoded.numberOfChannels || 1);
      const length = Math.min(MAX_RECORD_SECONDS * decoded.sampleRate, decoded.length);
      const mono = new Float32Array(length);
      for (let channelIndex = 0; channelIndex < channels; channelIndex += 1) {
        const channel = decoded.getChannelData(channelIndex);
        for (let index = 0; index < length; index += 1) mono[index] += (channel[index] || 0) / channels;
      }
      return encodeWavSamples(mono, decoded.sampleRate);
    }
    const length = Math.min(
      MAX_RECORD_SECONDS * targetRate,
      Math.max(1, Math.ceil((decoded.duration || 0) * targetRate))
    );
    const offline = new OfflineAudioContext(1, length, targetRate);
    const source = offline.createBufferSource();
    source.buffer = decoded;
    source.connect(offline.destination);
    source.start(0);
    const rendered = await offline.startRendering();
    return encodeWavSamples(rendered.getChannelData(0), targetRate);
  }

  function releaseVoiceStream() {
    if (state.voiceTimer) {
      clearInterval(state.voiceTimer);
      state.voiceTimer = null;
    }
    if (state.mediaStream) {
      state.mediaStream.getTracks().forEach((track) => track.stop());
      state.mediaStream = null;
    }
  }

  function cancelVoiceCapture() {
    if (!state.recording) return;
    state.voiceCancel = true;
    const recorder = state.mediaRecorder;
    if (recorder && recorder.state !== "inactive") {
      try {
        recorder.stop();
      } catch (_err) {
        finishVoiceRecording(recorder.mimeType || "audio/webm");
      }
    } else {
      finishVoiceRecording("audio/webm");
    }
  }

  function stopVoiceRecording() {
    const recorder = state.mediaRecorder;
    if (!state.recording || !recorder) return;
    if (recorder.state !== "inactive") {
      try {
        recorder.stop();
      } catch (_err) {
        finishVoiceRecording(recorder.mimeType || "audio/webm");
      }
    } else {
      finishVoiceRecording(recorder.mimeType || "audio/webm");
    }
  }

  function finishVoiceRecording(mimeType) {
    releaseVoiceStream();
    const chunks = state.voiceChunks.slice();
    state.voiceChunks = [];
    const cancelled = state.voiceCancel;
    state.voiceCancel = false;
    state.recording = false;
    state.mediaRecorder = null;
    if (cancelled || !chunks.length) {
      renderComposer();
      return;
    }
    state.voiceBusy = true;
    renderComposer();
    transcribeRecordedAudio(new Blob(chunks, { type: mimeType || "audio/webm" }));
  }

  async function transcribeRecordedAudio(blob) {
    try {
      const arrayBuffer = await blob.arrayBuffer();
      const AudioCtor = window.AudioContext || window.webkitAudioContext;
      if (!AudioCtor) throw new Error("当前浏览器不支持音频处理，请换用新版 Chrome / Edge。");
      const audioContext = new AudioCtor();
      let decoded;
      try {
        decoded = await audioContext.decodeAudioData(arrayBuffer.slice(0));
      } finally {
        try {
          await audioContext.close();
        } catch (_err) {
          // 已经关闭时忽略。
        }
      }
      const wavBlob = await encodeWavMono16k(decoded);
      const response = await fetch("/api/voice/transcribe", {
        method: "POST",
        headers: { Accept: "application/json", "Content-Type": "audio/wav" },
        body: wavBlob,
      });
      let data = null;
      try {
        data = await response.json();
      } catch (_err) {
        data = null;
      }
      if (!response.ok) {
        const error = new Error((data && data.error) || `语音识别失败（HTTP ${response.status}）`);
        error.status = response.status;
        throw error;
      }
      const text = data && typeof data.text === "string" ? data.text.trim() : "";
      if (!text) {
        showToast("没有识别到语音内容，请靠近麦克风再试一次。", "info", 5000);
        return;
      }
      const current = refs.composerInput.value.trim();
      refs.composerInput.value = current ? `${current} ${text}` : text;
      onComposerInput();
      refs.composerInput.focus();
      showToast("语音已转成文字，确认后按 Enter 发送。", "success", 3200);
    } catch (err) {
      showToast(err.message || "语音识别失败，请重试。", "error", 8500);
      if (err.status === 400 && /API Key/.test(err.message)) openSettings();
    } finally {
      state.voiceBusy = false;
      renderComposer();
    }
  }

  async function toggleVoiceRecording() {
    if (state.busy || state.voiceBusy || state.voiceStarting) return;
    if (!voiceMasterEnabled()) return;
    if (state.recording) {
      stopVoiceRecording();
      return;
    }
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia || typeof MediaRecorder === "undefined") {
      showToast("当前浏览器不支持录音，请换用新版 Chrome / Edge。", "error", 6000);
      return;
    }
    if (!state.settings || !state.settings.api_key_set) {
      showToast("请先在设置里配置 API Key，再使用语音输入。", "info", 5000);
      openSettings();
      return;
    }
    state.voiceStarting = true;
    renderComposer();
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (err) {
      state.voiceStarting = false;
      renderComposer();
      showToast(
        err && err.name === "NotAllowedError"
          ? "无法使用麦克风：请在浏览器里允许麦克风权限。"
          : "无法打开麦克风，请检查录音设备后重试。",
        "error",
        7000
      );
      return;
    }
    state.voiceStarting = false;
    let recorder;
    try {
      recorder = new MediaRecorder(stream);
    } catch (_err) {
      stream.getTracks().forEach((track) => track.stop());
      renderComposer();
      showToast("当前浏览器无法录制音频，请换用新版 Chrome / Edge。", "error", 6000);
      return;
    }
    state.mediaStream = stream;
    state.mediaRecorder = recorder;
    state.voiceChunks = [];
    state.voiceStartedAt = Date.now();
    state.voiceCancel = false;
    state.recording = true;
    recorder.addEventListener("dataavailable", (event) => {
      if (event.data && event.data.size) state.voiceChunks.push(event.data);
    });
    recorder.addEventListener("stop", () => finishVoiceRecording(recorder.mimeType || "audio/webm"));
    try {
      recorder.start();
    } catch (_err) {
      releaseVoiceStream();
      state.recording = false;
      state.mediaRecorder = null;
      renderComposer();
      showToast("无法开始录音，请重试。", "error", 6000);
      return;
    }
    if (state.voiceTimer) clearInterval(state.voiceTimer);
    state.voiceTimer = window.setInterval(() => {
      if (!state.recording) return;
      if (Date.now() - state.voiceStartedAt >= MAX_RECORD_SECONDS * 1000) {
        stopVoiceRecording();
        return;
      }
      updateVoiceButton();
    }, 500);
    renderComposer();
    showToast("开始录音，再次点击麦克风停止并识别。", "info", 2600);
  }

  function autoResizeInput() {
    const input = refs.composerInput;
    input.style.height = "auto";
    input.style.height = `${Math.min(input.scrollHeight, 180)}px`;
  }

  function updateCharCount() {
    const length = refs.composerInput.value.length;
    if (length > 7000) {
      refs.charCount.hidden = false;
      refs.charCount.textContent = `${length} / ${MAX_CHARS}`;
    } else {
      refs.charCount.hidden = true;
      refs.charCount.textContent = "";
    }
  }

  function scrollToBottom() {
    window.requestAnimationFrame(() => {
      const scroller = refs.chatScroll;
      const previous = scroller.style.scrollBehavior;
      scroller.style.scrollBehavior = "auto";
      scroller.scrollTop = scroller.scrollHeight;
      scroller.style.scrollBehavior = previous;
    });
  }

  // ------------------------------------------------------------------
  // 交互：发消息、分叉、导航
  // ------------------------------------------------------------------

  function onComposerInput() {
    autoResizeInput();
    updateCharCount();
    refs.sendBtn.disabled =
      state.busy || state.recording || state.voiceBusy || state.voiceStarting || !refs.composerInput.value.trim();
  }

  function onBranchHere(assistantId) {
    if (state.busy) return;
    const node = state.byNode.get(assistantId);
    if (!node || node.role !== "assistant") {
      showToast("这条回答已经不存在了，请刷新页面后再试。", "error");
      return;
    }
    state.replyTargetId = assistantId;
    renderContextBar();
    renderConversation();
    renderComposer();
    refs.composerInput.focus();
    if (window.matchMedia("(max-width: 900px)").matches) {
      refs.composerInput.scrollIntoView({ block: "nearest", behavior: "smooth" });
    }
  }

  function cancelReplyTarget() {
    if (state.busy) return;
    state.replyTargetId = null;
    renderContextBar();
    renderConversation();
    renderComposer();
    refs.composerInput.focus();
  }

  async function onSuggestionClick(assistantId, text) {
    if (state.busy) return;
    const assistant = state.byNode.get(assistantId);
    if (!assistant || assistant.role !== "assistant") {
      showToast("这条建议所属的回答已经不存在了。", "error");
      return;
    }
    // 同一建议已经长成分支：直接跳过去，不重复调用模型。
    const existing = state.nodes.find(
      (node) =>
        node.role === "user" &&
        node.parent_id === assistantId &&
        node.content.trim() === text.trim()
    );
    if (existing) {
      const answer = lastAssistantOf(existing.id);
      state.currentId = answer ? answer.id : existing.id;
      state.replyTargetId = null;
      renderAll();
      scrollToBottom();
      closeSidebar();
      return;
    }
    await sendMessage(text, assistantId, { fromInput: false });
  }

  async function handleManualSend() {
    if (state.busy || state.recording || state.voiceBusy || state.voiceStarting) return;
    const text = refs.composerInput.value.trim();
    if (!text) {
      refs.composerInput.focus();
      return;
    }
    let parentId = null;
    if (state.replyTargetId && state.byNode.has(state.replyTargetId)) {
      parentId = state.replyTargetId;
    } else if (state.currentId) {
      const current = state.byNode.get(state.currentId);
      if (current && current.role === "assistant") parentId = current.id;
    }
    state.replyTargetId = null;
    await sendMessage(text, parentId, { fromInput: true });
  }

  async function sendMessage(text, parentId, { fromInput }) {
    const message = String(text || "").trim();
    if (!message || state.busy || state.recording || state.voiceBusy || state.voiceStarting) return false;

    if (parentId) {
      const parent = state.byNode.get(parentId);
      if (!parent || parent.role !== "assistant") {
        showToast("这条回答已经不存在了，请重新选择分叉位置。", "error");
        return false;
      }
      // 待回答的预览从分叉点开始显示，不把其它分支的内容混进来。
      state.currentId = parentId;
    }

    state.busy = true;
    state.pending = { parentId: parentId || null, text: message };
    state.editingNodeId = null;
    state.renameDraft = "";
    renderAll();
    scrollToBottom();

    try {
      const result = await api("/api/chat", {
        method: "POST",
        body: JSON.stringify({ parent_id: parentId || null, message, web_search: webSearchRequested() }),
      });
      applyTree(result.tree);
      state.currentId = result.assistant_id;
      state.replyTargetId = null;
      state.pending = null;
      state.busy = false;
      upsertTreeSummary(result.tree);
      if (fromInput) {
        refs.composerInput.value = "";
      }
      renderAll();
      scrollToBottom();
      refs.composerInput.focus();
      if (result.auto_compressed) {
        showToast("已自动压缩较早的上下文，保留最近几轮原文。", "info", 4500);
      } else if (result.auto_compress_error) {
        showToast(`自动压缩未成功，本次按原文发送：${result.auto_compress_error}`, "error", 8000);
      }
      if (result.web_search_meta && result.web_search_meta.requested) {
        if (result.web_search_meta.used) {
          showToast(`已完成联网搜索，找到 ${result.web_search_meta.sources.length} 个来源。`, "info", 3600);
        } else {
          showToast("已开启联网搜索，本次模型判断不需要搜索。", "info", 3600);
        }
      }
      // 让顶部「我的对话树」的顺序与后端一致；即使刷新失败也不丢当前已经得到的数据。
      refreshTrees()
        .then(() => {
          if (!state.busy) renderTreeSelect();
        })
        .catch(() => {});
      return true;
    } catch (err) {
      state.pending = null;
      state.busy = false;
      renderAll();
      refs.composerInput.focus();
      showToast(err.message || "发送失败，请稍后重试。", "error", 8500);
      if (err.status === 400 && /API Key/.test(err.message)) openSettings();
      return false;
    }
  }

  async function openTree(treeId) {
    if (state.busy) {
      showToast("正在生成回答，等这条写完再切换对话树。", "info");
      return;
    }
    cancelVoiceCapture();
    try {
      const result = await api(`/api/trees/${encodeURIComponent(treeId)}`);
      applyTree(result.tree);
      state.currentId = latestViewableNode(result.tree.nodes || []);
      state.replyTargetId = null;
      state.pending = null;
      state.editingNodeId = null;
      state.renameDraft = "";
      state.openBranchLevel = null;
      refs.composerInput.value = "";
      renderAll();
      scrollToBottom();
      closeSidebar();
    } catch (err) {
      showToast(err.message, "error");
      if (err.status === 404) {
        try {
          await refreshTrees();
        } catch (_err) {
          // 下面统一渲染
        }
        if (state.trees.length) await openTree(state.trees[0].id);
        else startNewTree();
      }
    }
  }

  function startNewTree() {
    if (state.busy) {
      showToast("正在生成回答，等这条写完再开新的对话树。", "info");
      return;
    }
    cancelVoiceCapture();
    state.treeId = null;
    state.tree = null;
    state.nodes = [];
    state.byNode = new Map();
    state.checkpoints = [];
    state.currentId = null;
    state.replyTargetId = null;
    state.pending = null;
    state.expandedChains = new Set();
    state.openBranchLevel = null;
    state.editingNodeId = null;
    state.renameDraft = "";
    state.menuNodeId = null;
    state.contextBusy = null;
    if (state.summaryOpen) closeSummaryModal({ restoreFocus: false });
    refs.composerInput.value = "";
    renderAll();
    closeSidebar();
    refs.composerInput.focus();
    if (window.matchMedia("(max-width: 900px)").matches) {
      refs.sidebarScrim.hidden = true;
    }
  }

  async function deleteCurrentTree() {
    if (state.busy) {
      showToast("正在生成回答，等这条写完再删除对话树。", "info");
      return;
    }
    if (!state.treeId || !state.tree) return;
    const confirmed = window.confirm(
      `删除「${state.tree.title || "未命名对话树"}」？\n这棵树里的所有分支和回答都会被删除，无法恢复。`
    );
    if (!confirmed) return;
    try {
      await api(`/api/trees/${encodeURIComponent(state.treeId)}`, { method: "DELETE" });
      showToast("对话树已删除。", "success");
      await refreshTrees();
      if (state.trees.length) await openTree(state.trees[0].id);
      else startNewTree();
    } catch (err) {
      showToast(err.message || "删除失败，请重试。", "error");
    }
  }

  // ------------------------------------------------------------------
  // 分支操作：节点菜单、重命名、删除子树、折叠
  // ------------------------------------------------------------------

  function closeNodeMenu() {
    if (!refs.nodeMenu) return;
    refs.nodeMenu.hidden = true;
    state.menuNodeId = null;
    refs.treeMap.querySelectorAll('.tree-more-btn[aria-expanded="true"]').forEach((button) => {
      button.setAttribute("aria-expanded", "false");
    });
  }

  function openNodeMenu(nodeId, anchor) {
    if (state.busy) return;
    const node = state.byNode.get(nodeId);
    if (!node || node.role !== "user") return;
    refs.nodeMenu.hidden = false;
    state.menuNodeId = nodeId;
    const isRoot = !node.parent_id;
    refs.nodeMenuRenameText.textContent = "重命名";
    refs.nodeMenuRename.title = isRoot
      ? "修改根问题在分支地图和对话树列表里的名称；不改变原问题和模型上下文"
      : "只改分支地图里的显示名称；不改变原问题和模型上下文";
    refs.nodeMenuDeleteText.textContent = isRoot ? "删除整棵树" : "删除这一支";
    refs.nodeMenuDelete.title = isRoot
      ? "删除整棵对话树及其全部内容"
      : "删除这个节点以及它下面的所有子分支；其它分支不受影响";

    refs.treeMap.querySelectorAll(".tree-more-btn").forEach((button) => {
      button.setAttribute("aria-expanded", button.dataset.moreId === nodeId ? "true" : "false");
    });

    const rect = anchor.getBoundingClientRect();
    const menuRect = refs.nodeMenu.getBoundingClientRect();
    const menuWidth = menuRect.width || refs.nodeMenu.offsetWidth || 160;
    const menuHeight = menuRect.height || refs.nodeMenu.offsetHeight || 80;
    const margin = 8;
    let left = Math.min(Math.max(margin, rect.right - menuWidth), window.innerWidth - menuWidth - margin);
    let top = rect.bottom + 4;
    if (top + menuHeight > window.innerHeight - margin) top = rect.top - menuHeight - 4;
    top = Math.max(margin, top);
    refs.nodeMenu.style.left = `${Math.round(left)}px`;
    refs.nodeMenu.style.top = `${Math.round(top)}px`;
  }

  function startRename(nodeId) {
    if (state.busy || state.renameSaving) return;
    const node = state.byNode.get(nodeId);
    if (!node || node.role !== "user") return;
    closeNodeMenu();
    state.editingNodeId = nodeId;
    state.renameDraft = typeof node.title === "string" ? node.title : "";
    renderTreeMap();
    window.requestAnimationFrame(() => {
      const input = refs.treeMap.querySelector(".tree-rename-input");
      if (!input) return;
      input.focus();
      input.select();
      if (window.matchMedia("(max-width: 900px)").matches) input.scrollIntoView({ block: "nearest" });
    });
  }

  function cancelRename() {
    if (state.renameSaving) return;
    state.editingNodeId = null;
    state.renameDraft = "";
    renderTreeMap();
  }

  async function saveRename(nodeId) {
    if (state.renameSaving || state.busy) return;
    const node = state.byNode.get(nodeId);
    if (!node) {
      cancelRename();
      return;
    }
    const input = refs.treeMap.querySelector(".tree-rename-input");
    const raw = input ? input.value : state.renameDraft;
    if (raw.trim().length > 60) {
      showToast("名称太长了，请控制在 60 个字符以内。", "error");
      return;
    }
    state.renameSaving = true;
    try {
      const result = await api(`/api/nodes/${encodeURIComponent(nodeId)}`, {
        method: "PATCH",
        body: JSON.stringify({ title: raw }),
      });
      state.renameSaving = false;
      state.editingNodeId = null;
      state.renameDraft = "";
      applyTree(result.tree);
      upsertTreeSummary(result.tree);
      renderAll();
      if (raw.trim()) showToast(`已重命名为「${snippet(raw.trim(), 22)}」`, "success", 3000);
      else showToast("已恢复默认名称。", "success", 3000);
      refreshTrees()
        .then(() => {
          if (!state.busy) renderTreeSelect();
        })
        .catch(() => {});
    } catch (err) {
      state.renameSaving = false;
      showToast(err.message || "重命名失败，请重试。", "error", 8000);
      const again = refs.treeMap.querySelector(".tree-rename-input");
      if (again) {
        again.focus();
        again.select();
      }
    }
  }

  function toggleFoldLongChains() {
    if (state.busy || !state.treeId) return;
    state.foldLongChains = !state.foldLongChains;
    writeUiStorage(`${UI_STORAGE_PREFIX}.foldLongChains`, state.foldLongChains);
    if (state.foldLongChains) {
      // 每次重新打开这个开关时，先把之前手动展开的链条也重新收起来。
      state.expandedChains.clear();
      persistTreeUiState();
    }
    if (state.fullMapOpen) {
      renderFullMap();
      fitFullMap();
    }
    showToast(
      state.foldLongChains
        ? "已开启折叠长链：全图里的连续单链会收成可展开的摘要。"
        : "已关闭折叠长链，完整路径已展开。",
      "info",
      3000
    );
  }

  async function deleteBranchAt(nodeId) {
    if (state.busy) return;
    const node = state.byNode.get(nodeId);
    if (!node || node.role !== "user") return;
    if (!node.parent_id) {
      deleteCurrentTree();
      return;
    }
    const parentAssistantId = node.parent_id;
    const { children } = buildUserChildren();
    const removedUserIds = new Set();
    const collectUsers = (id) => {
      removedUserIds.add(id);
      for (const child of children.get(id) || []) collectUsers(child.id);
    };
    collectUsers(nodeId);
    const removedAllIds = new Set();
    for (const item of state.nodes) {
      if (removedUserIds.has(item.id)) removedAllIds.add(item.id);
      else if (item.role === "assistant" && removedUserIds.has(item.parent_id)) removedAllIds.add(item.id);
    }
    const questionCount = removedUserIds.size;
    const label = snippet(nodeLabel(node), 24);
    const tail = questionCount > 1 ? `，以及下面的 ${questionCount - 1} 个问题` : "";
    const confirmed = window.confirm(
      `删除「${label}」${tail}？\n\n将删除 ${questionCount} 个问题和它们的回答（共 ${questionCount * 2} 条消息）。\n` +
        "它下面的所有子分支都会一起删除；其它分支不受影响。此操作无法撤销。"
    );
    if (!confirmed) return;
    try {
      const result = await api(`/api/nodes/${encodeURIComponent(nodeId)}`, { method: "DELETE" });
      applyTree(result.tree);
      const stillThere = Boolean(state.currentId && state.byNode.has(state.currentId) && !removedAllIds.has(state.currentId));
      if (!stillThere) {
        // 正在看的节点被删了：落回它的父回答；父回答不可用时退到最近一条回答。
        state.currentId = state.byNode.has(parentAssistantId)
          ? parentAssistantId
          : latestViewableNode(state.nodes);
      }
      if (state.replyTargetId && (!state.byNode.has(state.replyTargetId) || removedAllIds.has(state.replyTargetId))) {
        state.replyTargetId = null;
      }
      state.editingNodeId = null;
      state.renameDraft = "";
      state.menuNodeId = null;
      state.openBranchLevel = null;
      const aliveUserIds = new Set(state.nodes.filter((item) => item.role === "user").map((item) => item.id));
      state.expandedChains = new Set(Array.from(state.expandedChains).filter((id) => aliveUserIds.has(id)));
      persistTreeUiState();
      upsertTreeSummary(result.tree);
      renderAll();
      scrollToBottom();
      refreshTrees()
        .then(() => {
          if (!state.busy) renderTreeSelect();
        })
        .catch(() => {});
      showToast(`已删除 ${result.deleted_questions} 个问题、${result.deleted_count} 条消息。`, "success", 3600);
    } catch (err) {
      showToast(err.message || "删除失败，请重试。", "error", 8500);
    }
  }

  // ------------------------------------------------------------------
  // 侧栏分界线：拖动调整宽度
  // ------------------------------------------------------------------

  function maxSidebarWidth() {
    return Math.max(MIN_SIDEBAR_WIDTH, Math.min(MAX_SIDEBAR_WIDTH, window.innerWidth - MIN_MAIN_WIDTH));
  }

  function clampDesiredSidebarWidth(width) {
    const numeric = Number(width);
    if (!Number.isFinite(numeric)) return DEFAULT_SIDEBAR_WIDTH;
    return Math.min(MAX_SIDEBAR_WIDTH, Math.max(MIN_SIDEBAR_WIDTH, Math.round(numeric)));
  }

  function applySidebarWidth() {
    const desired = clampDesiredSidebarWidth(state.sidebarWidth);
    const maximum = maxSidebarWidth();
    const effective = Math.min(desired, maximum);
    document.documentElement.style.setProperty("--sidebar-width", `${effective}px`);
    if (refs.sidebarResizer) {
      refs.sidebarResizer.setAttribute("aria-valuemin", String(MIN_SIDEBAR_WIDTH));
      refs.sidebarResizer.setAttribute("aria-valuemax", String(maximum));
      refs.sidebarResizer.setAttribute("aria-valuenow", String(effective));
      refs.sidebarResizer.title = `拖动调整侧栏宽度（当前 ${effective}px），双击恢复默认宽度`;
    }
    return effective;
  }

  function setSidebarWidth(width, { persist = true } = {}) {
    state.sidebarWidth = clampDesiredSidebarWidth(width);
    const effective = applySidebarWidth();
    if (persist) writeUiStorage(SIDEBAR_WIDTH_STORAGE_KEY, state.sidebarWidth);
    return effective;
  }

  function resetSidebarWidth() {
    if (window.matchMedia("(max-width: 900px)").matches) return;
    setSidebarWidth(DEFAULT_SIDEBAR_WIDTH, { persist: true });
  }

  function onSidebarResizerKeydown(event) {
    if (window.matchMedia("(max-width: 900px)").matches) return;
    if (event.key === "Home") {
      event.preventDefault();
      resetSidebarWidth();
      return;
    }
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    event.preventDefault();
    const current = refs.sidebar.getBoundingClientRect().width;
    const delta = event.key === "ArrowLeft" ? -16 : 16;
    const next = Math.min(maxSidebarWidth(), current + delta);
    setSidebarWidth(next, { persist: true });
  }

  function startSidebarResize(event) {
    if (window.matchMedia("(max-width: 900px)").matches) return;
    if (event.pointerType === "mouse" && event.button !== 0) return;
    event.preventDefault();
    closeNodeMenu();
    const startX = event.clientX;
    const startWidth = refs.sidebar.getBoundingClientRect().width;
    state.resizingSidebar = true;
    refs.sidebarResizer.classList.add("is-dragging");
    document.body.classList.add("sidebar-resizing");
    try {
      refs.sidebarResizer.setPointerCapture(event.pointerId);
    } catch (_err) {
      // 某些自动化或旧浏览器不支持 pointer capture；window 上的监听仍然有效。
    }
    const onMove = (moveEvent) => {
      if (!state.resizingSidebar) return;
      const next = Math.min(maxSidebarWidth(), startWidth + (moveEvent.clientX - startX));
      setSidebarWidth(next, { persist: false });
    };
    const onFinish = (finishEvent) => {
      if (!state.resizingSidebar) return;
      state.resizingSidebar = false;
      refs.sidebarResizer.classList.remove("is-dragging");
      document.body.classList.remove("sidebar-resizing");
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onFinish);
      window.removeEventListener("pointercancel", onFinish);
      try {
        if (finishEvent && refs.sidebarResizer.hasPointerCapture(finishEvent.pointerId)) {
          refs.sidebarResizer.releasePointerCapture(finishEvent.pointerId);
        }
      } catch (_err) {
        // 忽略已经释放的 pointer capture。
      }
      writeUiStorage(SIDEBAR_WIDTH_STORAGE_KEY, clampDesiredSidebarWidth(state.sidebarWidth));
    };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onFinish);
    window.addEventListener("pointercancel", onFinish);
  }

  function openSidebar() {
    document.body.classList.add("sidebar-open");
    refs.sidebarScrim.hidden = false;
  }

  function closeSidebar() {
    closeNodeMenu();
    document.body.classList.remove("sidebar-open");
    refs.sidebarScrim.hidden = true;
  }

  // ------------------------------------------------------------------
  // 设置面板
  // ------------------------------------------------------------------

  function setSettingsFeedback(message, type = "") {
    const el = refs.settingsFeedback;
    if (!message) {
      el.hidden = true;
      el.textContent = "";
      el.className = "settings-feedback";
      return;
    }
    el.hidden = false;
    el.textContent = message;
    el.className = `settings-feedback${type === "error" ? " error" : ""}`;
  }

  function populateSettingsForm() {
    const s = state.settings || {
      base_url: DEFAULT_BASE_URL,
      model: DEFAULT_MODEL,
      api_key_set: false,
      api_key_hint: "",
      api_key_source: "",
      auto_compress: false,
      compress_threshold: DEFAULT_COMPRESS_THRESHOLD,
      compress_keep_recent: DEFAULT_COMPRESS_KEEP_RECENT,
      thinking_enabled: DEFAULT_THINKING_ENABLED,
      reasoning_effort: DEFAULT_REASONING_EFFORT,
      web_search_enabled: true,
      voice_input_enabled: true,
    };
    refs.settingsBaseUrl.value = s.base_url || DEFAULT_BASE_URL;
    refs.settingsModel.value = s.model || DEFAULT_MODEL;
    refs.settingsApiKey.value = "";
    refs.settingsAutoCompress.checked = Boolean(s.auto_compress);
    refs.settingsCompressThreshold.value = String(s.compress_threshold ?? DEFAULT_COMPRESS_THRESHOLD);
    refs.settingsCompressKeepRecent.value = String(s.compress_keep_recent ?? DEFAULT_COMPRESS_KEEP_RECENT);
    refs.settingsWebSearchEnabled.checked = s.web_search_enabled !== false;
    refs.settingsVoiceInputEnabled.checked = s.voice_input_enabled !== false;
    const keyInput = refs.settingsApiKey;
    const help = refs.apiKeyHelp;
    help.classList.remove("env-note");
    if (s.api_key_set && s.api_key_source === "environment") {
      keyInput.placeholder = "已从环境变量读取，无需填写";
      help.textContent = "已从环境变量 DEEPSEEK_API_KEY 读取，无需在这里填写；这里的输入不会覆盖环境变量。";
      help.classList.add("env-note");
    } else if (s.api_key_set) {
      const hint = s.api_key_hint ? `（尾号 ${s.api_key_hint}）` : "";
      keyInput.placeholder = `已保存${hint}，留空表示不修改`;
      help.textContent = "只保存在这台电脑的本地数据库里，不会发送到别处；留空表示沿用已保存的 Key。";
    } else {
      keyInput.placeholder = "粘贴你的 API Key";
      help.textContent = "只保存在这台电脑的本地数据库里，不会发送到别处。";
    }
    refs.settingsClearKeyBtn.hidden = !(s.api_key_set && s.api_key_source === "saved");
    updateSettingsButtons();
  }

  function updateSettingsButtons() {
    const busy = state.settingsBusy || state.settingsTesting || state.settingsSaving;
    refs.settingsSaveBtn.disabled = busy;
    refs.settingsTestBtn.disabled = busy;
    refs.settingsClearKeyBtn.disabled = busy;
    refs.settingsCloseBtn.disabled = state.settingsSaving || state.settingsTesting;
    refs.settingsTestBtn.textContent = state.settingsTesting ? "测试中…" : "测试连接";
    refs.settingsSaveBtn.textContent = state.settingsSaving ? "保存中…" : "保存设置";
  }

  function openSettings() {
    populateSettingsForm();
    setSettingsFeedback("");
    refs.settingsModal.hidden = false;
    state.modalOpen = true;
    const s = state.settings;
    const firstField = !s || !s.api_key_set ? refs.settingsApiKey : refs.settingsModel;
    window.requestAnimationFrame(() => firstField.focus());
  }

  function closeSettings(force = false) {
    if (!force && (state.settingsSaving || state.settingsTesting)) return;
    refs.settingsModal.hidden = true;
    state.modalOpen = false;
    setSettingsFeedback("");
    if (!state.busy) refs.composerInput.focus();
  }

  function collectSettingsForm() {
    const payload = {
      base_url: refs.settingsBaseUrl.value.trim(),
      model: refs.settingsModel.value.trim(),
      auto_compress: Boolean(refs.settingsAutoCompress.checked),
      compress_threshold: Number(refs.settingsCompressThreshold.value),
      compress_keep_recent: Number(refs.settingsCompressKeepRecent.value),
      web_search_enabled: Boolean(refs.settingsWebSearchEnabled.checked),
      voice_input_enabled: Boolean(refs.settingsVoiceInputEnabled.checked),
    };
    const key = refs.settingsApiKey.value.trim();
    if (key) payload.api_key = key;
    return payload;
  }

  function validateSettingsForm(payload) {
    if (!payload.base_url || !/^https?:\/\//i.test(payload.base_url)) {
      return "Base URL 需要以 http:// 或 https:// 开头。";
    }
    if (!payload.model) return "模型名称不能为空。";
    if (
      !Number.isInteger(payload.compress_threshold) ||
      payload.compress_threshold < MIN_COMPRESS_THRESHOLD ||
      payload.compress_threshold > MAX_COMPRESS_THRESHOLD
    ) {
      return `自动压缩阈值需要是 ${MIN_COMPRESS_THRESHOLD}–${MAX_COMPRESS_THRESHOLD} 之间的整数。`;
    }
    if (
      !Number.isInteger(payload.compress_keep_recent) ||
      payload.compress_keep_recent < MIN_KEEP_RECENT_TURNS ||
      payload.compress_keep_recent > MAX_KEEP_RECENT_TURNS
    ) {
      return `保留最近原文的轮数需要是 ${MIN_KEEP_RECENT_TURNS}–${MAX_KEEP_RECENT_TURNS} 之间的整数。`;
    }
    if (!(state.settings && state.settings.api_key_set) && !payload.api_key) {
      return "请填写 API Key（或关闭设置后，在环境变量里配置 DEEPSEEK_API_KEY）。";
    }
    return "";
  }

  async function testSettings() {
    if (state.settingsBusy) return;
    const payload = collectSettingsForm();
    const validationError = validateSettingsForm(payload);
    if (validationError) {
      setSettingsFeedback(validationError, "error");
      return;
    }
    state.settingsBusy = true;
    state.settingsTesting = true;
    updateSettingsButtons();
    setSettingsFeedback("正在连接模型服务…");
    try {
      const result = await api("/api/settings/test", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      let message = result.message || "连接成功。";
      if (Array.isArray(result.models) && result.models.length) {
        message += ` 可用模型：${result.models.slice(0, 8).join("、")}${result.models.length > 8 ? " 等" : ""}。`;
      }
      message += " 测试通过，记得点「保存设置」。";
      setSettingsFeedback(message);
    } catch (err) {
      setSettingsFeedback(err.message || "测试连接失败。", "error");
    } finally {
      state.settingsBusy = false;
      state.settingsTesting = false;
      updateSettingsButtons();
    }
  }

  async function saveSettings(event) {
    if (event) event.preventDefault();
    if (state.settingsBusy) return;
    const payload = collectSettingsForm();
    const validationError = validateSettingsForm(payload);
    if (validationError) {
      setSettingsFeedback(validationError, "error");
      return;
    }
    state.settingsBusy = true;
    state.settingsSaving = true;
    updateSettingsButtons();
    setSettingsFeedback("正在保存…");
    try {
      const result = await api("/api/settings", {
        method: "PUT",
        body: JSON.stringify(payload),
      });
      state.settings = result;
      renderSettingsSummary();
      renderContextBar();
      renderWebSearchStatus();
      updateVoiceButton();
      updateThinkingControls();
      state.settingsBusy = false;
      state.settingsSaving = false;
      closeSettings(true);
      showToast("设置已保存，可以开始聊天了。", "success", 4200);
      refs.composerInput.focus();
    } catch (err) {
      setSettingsFeedback(err.message || "保存失败，请重试。", "error");
      state.settingsBusy = false;
      state.settingsSaving = false;
    } finally {
      updateSettingsButtons();
    }
  }

  async function clearSavedKey() {
    if (state.settingsBusy) return;
    if (!window.confirm("清除保存在这台电脑上的 API Key？环境变量里的 Key 不受影响。")) return;
    state.settingsBusy = true;
    updateSettingsButtons();
    try {
      const result = await api("/api/settings", {
        method: "PUT",
        body: JSON.stringify({ clear_api_key: true }),
      });
      state.settings = result;
      populateSettingsForm();
      renderSettingsSummary();
      renderContextBar();
      setSettingsFeedback("已清除本地保存的 API Key。", "");
      showToast("已清除本地保存的 API Key。", "success");
    } catch (err) {
      setSettingsFeedback(err.message || "清除失败。", "error");
    } finally {
      state.settingsBusy = false;
      updateSettingsButtons();
    }
  }

  // ------------------------------------------------------------------
  // 绑定与启动
  // ------------------------------------------------------------------

  function bindEvents() {
    refs.themeToggle.addEventListener("click", () => {
      applyTheme(state.theme === "dark" ? "light" : "dark");
    });
    window.addEventListener("storage", (event) => {
      if (event.key === THEME_STORAGE_KEY) {
        applyTheme(event.newValue === JSON.stringify("dark") ? "dark" : "light", { persist: false });
      }
    });
    refs.menuBtn.addEventListener("click", openSidebar);
    refs.sidebarCloseBtn.addEventListener("click", closeSidebar);
    refs.sidebarScrim.addEventListener("click", closeSidebar);
    refs.sidebarResizer.addEventListener("pointerdown", startSidebarResize);
    refs.sidebarResizer.addEventListener("dblclick", resetSidebarWidth);
    refs.sidebarResizer.addEventListener("keydown", onSidebarResizerKeydown);
    window.addEventListener("resize", () => applySidebarWidth());
    refs.newTreeBtn.addEventListener("click", startNewTree);
    refs.topNewBtn.addEventListener("click", startNewTree);
    refs.deleteTreeBtn.addEventListener("click", deleteCurrentTree);

    refs.treeSelect.addEventListener("change", (event) => {
      const value = event.target.value;
      if (value && value !== state.treeId) openTree(value);
    });

    refs.treeMap.addEventListener("click", (event) => {
      const moreBtn = event.target.closest(".tree-more-btn");
      if (moreBtn) {
        event.stopPropagation();
        if (state.busy) return;
        const nodeId = moreBtn.dataset.moreId;
        if (state.menuNodeId === nodeId && !refs.nodeMenu.hidden) closeNodeMenu();
        else openNodeMenu(nodeId, moreBtn);
        return;
      }
      const branchBtn = event.target.closest(".path-branch-btn");
      if (branchBtn) {
        event.stopPropagation();
        closeNodeMenu();
        if (state.busy) {
          showToast("正在生成回答，等这条写完再切换同级分支。", "info");
          return;
        }
        if (state.editingNodeId) {
          state.editingNodeId = null;
          state.renameDraft = "";
        }
        const nodeId = branchBtn.dataset.branchId;
        state.openBranchLevel = state.openBranchLevel === nodeId ? null : nodeId;
        renderTreeMap();
        const again = Array.from(refs.treeMap.querySelectorAll(".path-branch-btn")).find(
          (button) => button.dataset.branchId === nodeId
        );
        if (again) again.focus({ preventScroll: true });
        return;
      }
      const siblingBtn = event.target.closest(".sibling-item");
      if (siblingBtn) {
        event.stopPropagation();
        closeNodeMenu();
        navigateToUserNode(siblingBtn.dataset.siblingId);
        return;
      }
      const nodeButton = event.target.closest(".path-node");
      if (!nodeButton) return;
      closeNodeMenu();
      navigateToUserNode(nodeButton.dataset.nodeId);
    });
    refs.openFullMapBtn.addEventListener("click", openFullMap);
    refs.fullMapCloseBtn.addEventListener("click", () => closeFullMap());
    refs.fullMapBackdrop.addEventListener("click", () => closeFullMap());
    refs.fullMapFoldBtn.addEventListener("click", toggleFoldLongChains);
    refs.fullMapZoomInBtn.addEventListener("click", () => zoomFullMapAt(1.2));
    refs.fullMapZoomOutBtn.addEventListener("click", () => zoomFullMapAt(1 / 1.2));
    refs.fullMapFitBtn.addEventListener("click", fitFullMap);
    refs.fullMapViewport.addEventListener("pointerdown", onFullMapPointerDown);
    refs.fullMapViewport.addEventListener("click", onFullMapClick);
    refs.fullMapViewport.addEventListener("wheel", onFullMapWheel, { passive: false });
    refs.fullMapViewport.addEventListener("keydown", onFullMapViewportKeydown);
    window.addEventListener("pointermove", onFullMapPointerMove);
    window.addEventListener("pointerup", onFullMapPointerUp);
    window.addEventListener("pointercancel", onFullMapPointerUp);
    window.addEventListener("resize", () => {
      if (state.fullMapOpen) fitFullMap();
    });
    refs.contextCompressBtn.addEventListener("click", compressCurrentContext);
    refs.contextMonitorBtn.addEventListener("click", openContextMonitor);
    refs.contextViewBtn.addEventListener("click", () => openSummaryModal());
    refs.contextRestoreBtn.addEventListener("click", restoreCurrentContext);
    refs.summaryCloseBtn.addEventListener("click", () => closeSummaryModal());
    refs.summaryCloseFootBtn.addEventListener("click", () => closeSummaryModal());
    refs.summaryBackdrop.addEventListener("click", () => closeSummaryModal());
    refs.summaryRestoreBtn.addEventListener("click", restoreCurrentContext);
    refs.contextMonitorCloseBtn.addEventListener("click", () => closeContextMonitor());
    refs.contextMonitorCloseFootBtn.addEventListener("click", () => closeContextMonitor());
    refs.contextMonitorBackdrop.addEventListener("click", () => closeContextMonitor());
    refs.contextMonitorCompressBtn.addEventListener("click", compressCurrentContext);
    refs.contextMonitorViewBtn.addEventListener("click", () => {
      closeContextMonitor({ restoreFocus: false });
      openSummaryModal(null, refs.contextViewBtn);
    });
    refs.nodeMenuRename.addEventListener("click", () => {
      const nodeId = state.menuNodeId;
      closeNodeMenu();
      if (nodeId) startRename(nodeId);
    });
    refs.nodeMenuDelete.addEventListener("click", () => {
      const nodeId = state.menuNodeId;
      closeNodeMenu();
      if (!nodeId) return;
      const node = state.byNode.get(nodeId);
      if (!node) return;
      if (node.parent_id) deleteBranchAt(nodeId);
      else deleteCurrentTree();
    });
    document.addEventListener("click", (event) => {
      if (!state.menuNodeId) return;
      if (event.target.closest("#node-menu") || event.target.closest(".tree-more-btn")) return;
      closeNodeMenu();
    });
    window.addEventListener("resize", closeNodeMenu);
    refs.treeMap.addEventListener("scroll", closeNodeMenu);

    refs.modelChip.addEventListener("click", openSettings);
    refs.bannerSettingsBtn.addEventListener("click", openSettings);
    refs.settingsCloseBtn.addEventListener("click", () => closeSettings());
    refs.modalBackdrop.addEventListener("click", () => closeSettings());
    refs.settingsForm.addEventListener("submit", saveSettings);
    refs.settingsTestBtn.addEventListener("click", testSettings);
    refs.settingsClearKeyBtn.addEventListener("click", clearSavedKey);

    refs.replyTargetCancel.addEventListener("click", cancelReplyTarget);
    refs.voiceBtn.addEventListener("click", toggleVoiceRecording);
    refs.webSearchBtn.addEventListener("click", () => {
      if (state.busy || state.recording || state.voiceBusy || state.voiceStarting) return;
      if (!webSearchAvailable()) {
        showToast("DeepSeek 联网搜索仅支持 deepseek-flash 模型，请先在设置里切换。", "info", 4500);
        return;
      }
      state.webSearchEnabled = !state.webSearchEnabled;
      writeUiStorage(`${UI_STORAGE_PREFIX}.webSearch`, state.webSearchEnabled);
      renderComposer();
      showToast(state.webSearchEnabled ? "已开启 DeepSeek 联网搜索。" : "已关闭联网搜索。", "info", 2400);
    });
    refs.thinkingBtn.addEventListener("click", () => {
      if (state.thinkingSaving || state.busy || state.recording || state.voiceBusy || state.voiceStarting) return;
      updateThinkingSettings({ thinking_enabled: !thinkingEnabled() });
    });
    refs.thinkingEffortSelect.addEventListener("change", () => {
      if (state.thinkingSaving || state.busy) return;
      const effort = refs.thinkingEffortSelect.value;
      if (UI_REASONING_EFFORTS.includes(effort)) updateThinkingSettings({ reasoning_effort: effort });
    });
    refs.composer.addEventListener("submit", (event) => {
      event.preventDefault();
      handleManualSend();
    });
    refs.composerInput.addEventListener("input", onComposerInput);
    refs.composerInput.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && !event.shiftKey && !event.isComposing && event.keyCode !== 229) {
        event.preventDefault();
        handleManualSend();
      }
    });

    refs.exampleChips.forEach((chip) => {
      chip.addEventListener("click", () => {
        refs.composerInput.value = chip.dataset.example || "";
        onComposerInput();
        refs.composerInput.focus();
      });
    });

    document.addEventListener("keydown", (event) => {
      if (event.key !== "Escape") return;
      if (state.modalOpen) closeSettings();
      else if (state.summaryOpen) closeSummaryModal();
      else if (state.monitorOpen) closeContextMonitor();
      else if (state.fullMapOpen) closeFullMap();
      else if (state.menuNodeId) closeNodeMenu();
      else if (state.editingNodeId) cancelRename();
      else if (document.body.classList.contains("sidebar-open")) closeSidebar();
    });
  }

  async function init() {
    state.foldLongChains = readUiStorage(`${UI_STORAGE_PREFIX}.foldLongChains`, false) === true;
    state.webSearchEnabled = readUiStorage(`${UI_STORAGE_PREFIX}.webSearch`, false) === true;
    cacheRefs();
    state.theme = document.documentElement.dataset.theme === "light" ? "light" : "dark";
    applyTheme(state.theme, { persist: false });
    const savedSidebarWidth = Number(readUiStorage(SIDEBAR_WIDTH_STORAGE_KEY, DEFAULT_SIDEBAR_WIDTH));
    state.sidebarWidth = clampDesiredSidebarWidth(
      Number.isFinite(savedSidebarWidth) ? savedSidebarWidth : DEFAULT_SIDEBAR_WIDTH
    );
    applySidebarWidth();
    bindEvents();

    let settingsError = null;
    try {
      state.settings = await api("/api/settings");
    } catch (err) {
      settingsError = err;
    }
    try {
      await refreshTrees();
    } catch (err) {
      showToast("读取对话树失败：" + err.message, "error", 8500);
    }

    if (state.trees.length) {
      await openTree(state.trees[0].id);
    } else {
      startNewTree();
    }
    renderSettingsSummary();

    if (settingsError) {
      showToast("读取设置失败：" + settingsError.message, "error", 8500);
    } else if (state.settings && !state.settings.api_key_set) {
      window.setTimeout(() => {
        if (!state.modalOpen && !state.busy) openSettings();
      }, 420);
    }
  }

  init();
})();
