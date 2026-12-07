import { useEffect, useRef, useState } from "react";
import { Version, previewUrl } from "../api";

const PREVIEW_CSP =
  "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; " +
  "img-src data:; font-src data:; connect-src 'none'; form-action 'none'; base-uri 'none';";

const SHIM = `
(function () {
  var SCOPE = "__SCOPE__";
  var PARENT_ORIGIN = "__PARENT_ORIGIN__";
  // Seed synchronously so page scripts never read an empty store before postMessage init.
  var cache = Object.create(null);
  var seeded = __INITIAL__;
  Object.keys(seeded || {}).forEach(function (key) {
    cache[key] = String(seeded[key]);
  });
  function persist(type, key, value) {
    window.parent.postMessage({ type: type, scope: SCOPE, key: key, value: value }, PARENT_ORIGIN);
  }
  var api = {
    getItem: function (key) {
      key = String(key);
      return Object.prototype.hasOwnProperty.call(cache, key) ? cache[key] : null;
    },
    setItem: function (key, value) {
      key = String(key);
      cache[key] = String(value);
      persist("yiye-storage-set", key, cache[key]);
    },
    removeItem: function (key) {
      key = String(key);
      delete cache[key];
      persist("yiye-storage-remove", key, null);
    },
    clear: function () {
      cache = Object.create(null);
      persist("yiye-storage-clear", null, null);
    },
    key: function (index) {
      return Object.keys(cache)[index] || null;
    },
    get length() {
      return Object.keys(cache).length;
    }
  };
  try {
    Object.defineProperty(window, "localStorage", {
      configurable: true,
      get: function () {
        return api;
      }
    });
  } catch (err) {
    /* ignore */
  }
  window.addEventListener("message", function (event) {
    var data = event.data;
    if (!data || data.type !== "yiye-storage-init" || data.scope !== SCOPE) return;
    cache = Object.create(null);
    var values = data.values || {};
    Object.keys(values).forEach(function (key) {
      cache[key] = String(values[key]);
    });
  });
  persist("yiye-storage-ready", null, null);
})();
`;

function embedJson(value: unknown): string {
  return JSON.stringify(value)
    .replace(/</g, "\\u003c")
    .replace(/>/g, "\\u003e")
    .replace(/&/g, "\\u0026")
    .replace(/\u2028/g, "\\u2028")
    .replace(/\u2029/g, "\\u2029");
}

function bagKey(projectId: string, versionId: string) {
  return "yiye:preview:" + projectId + ":" + versionId;
}

function readBag(key: string): Record<string, string> {
  try {
    const raw = localStorage.getItem(key);
    if (!raw) return {};
    const parsed = JSON.parse(raw) as Record<string, unknown>;
    const out: Record<string, string> = {};
    Object.keys(parsed || {}).forEach((name) => {
      out[name] = String(parsed[name]);
    });
    return out;
  } catch {
    return {};
  }
}

function writeBag(key: string, values: Record<string, string>) {
  localStorage.setItem(key, JSON.stringify(values));
}

const MOBILE_GUARD = `
<style id="yiye-preview-mobile">
html {
  width: 100% !important;
  max-width: 100% !important;
  overflow-x: hidden !important;
  overflow-y: auto !important;
  -webkit-overflow-scrolling: touch;
  box-sizing: border-box;
}
body {
  width: 100% !important;
  max-width: 100% !important;
  min-width: 0 !important;
  min-height: 100% !important;
  height: auto !important;
  overflow-x: hidden !important;
  overflow-y: visible !important;
  box-sizing: border-box;
}
*, *::before, *::after { box-sizing: border-box; }
img, video, canvas, svg {
  max-width: 100% !important;
  height: auto;
}
pre, code {
  max-width: 100%;
  white-space: pre-wrap;
  word-break: break-word;
}
table {
  max-width: 100%;
}
</style>
<script>
(function () {
  var SCOPE = "__SCOPE__";
  var PARENT_ORIGIN = "__PARENT_ORIGIN__";
  function reportHeight() {
    try {
      var doc = document.documentElement;
      var body = document.body;
      var height = Math.max(
        doc ? doc.scrollHeight : 0,
        doc ? doc.offsetHeight : 0,
        body ? body.scrollHeight : 0,
        body ? body.offsetHeight : 0
      );
      parent.postMessage(
        { type: "yiye-preview-height", scope: SCOPE, height: height },
        PARENT_ORIGIN
      );
    } catch (err) {}
  }
  function unlockScroll() {
    try {
      document.documentElement.style.setProperty("overflow-y", "auto", "important");
      document.documentElement.style.setProperty("overflow-x", "hidden", "important");
      document.documentElement.style.setProperty("height", "auto", "important");
      if (document.body) {
        document.body.style.setProperty("overflow-x", "hidden", "important");
        document.body.style.setProperty("overflow-y", "visible", "important");
        document.body.style.setProperty("height", "auto", "important");
        document.body.style.setProperty("min-height", "100%", "important");
      }
    } catch (err) {}
  }
  function tick() {
    unlockScroll();
    reportHeight();
  }
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", tick);
  } else {
    tick();
  }
  window.addEventListener("load", tick);
  window.addEventListener("resize", reportHeight);
  setTimeout(tick, 50);
  setTimeout(tick, 300);
  setTimeout(tick, 1000);
  try {
    if (window.ResizeObserver && document.body) {
      new ResizeObserver(reportHeight).observe(document.body);
    }
  } catch (err) {}
})();
</script>`;

function injectPreview(
  html: string,
  scope: string,
  parentOrigin: string,
  initial: Record<string, string>,
): string {
  const origin = parentOrigin || "*";
  const shim =
    "<script>" +
    SHIM.split("__SCOPE__")
      .join(scope)
      .split("__PARENT_ORIGIN__")
      .join(origin)
      .split("__INITIAL__")
      .join(embedJson(initial)) +
    "</script>";
  const mobileGuard = MOBILE_GUARD.split("__SCOPE__")
    .join(scope)
    .split("__PARENT_ORIGIN__")
    .join(origin);
  const csp = '<meta http-equiv="Content-Security-Policy" content="' + PREVIEW_CSP + '" />';
  const viewport =
    '<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, viewport-fit=cover" />';
  let page = html.replace(/<meta[^>]*name=["']viewport["'][^>]*>/gi, "");
  const lower = page.toLowerCase();
  const headInject = csp + viewport + mobileGuard + shim;
  const headAt = lower.indexOf("<head");
  if (headAt >= 0) {
    const close = page.indexOf(">", headAt);
    if (close >= 0) {
      return page.slice(0, close + 1) + headInject + page.slice(close + 1);
    }
  }
  const htmlAt = lower.indexOf("<html");
  if (htmlAt >= 0) {
    const close = page.indexOf(">", htmlAt);
    if (close >= 0) {
      return page.slice(0, close + 1) + "<head>" + headInject + "</head>" + page.slice(close + 1);
    }
  }
  return headInject + page;
}

export function Frame({ projectId, version }: { projectId: string; version: Version }) {
  const scope = bagKey(projectId, version.id);
  const [srcdoc, setSrcdoc] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [frameHeight, setFrameHeight] = useState<number | null>(null);
  const iframeRef = useRef<HTMLIFrameElement>(null);

  useEffect(() => {
    let cancelled = false;
    setSrcdoc(null);
    setError(null);
    setFrameHeight(null);
    (async () => {
      try {
        const response = await fetch(previewUrl(projectId, version.id), { credentials: "include" });
        if (!response.ok) throw new Error("预览加载失败");
        const html = await response.text();
        if (cancelled) return;
        setSrcdoc(injectPreview(html, scope, window.location.origin, readBag(scope)));
      } catch (err) {
        if (!cancelled) setError(err instanceof Error ? err.message : "预览加载失败");
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [projectId, version.id, scope]);

  useEffect(() => {
    function onMessage(event: MessageEvent) {
      if (iframeRef.current && event.source !== iframeRef.current.contentWindow) return;
      // srcDoc frames use opaque origin "null"; reject anything else.
      if (event.origin !== "null" && event.origin !== window.location.origin) return;
      const data = event.data as {
        type?: string;
        scope?: string;
        key?: string | null;
        value?: string | null;
        height?: number;
      };
      if (!data || data.scope !== scope) return;
      if (data.type === "yiye-preview-height" && typeof data.height === "number" && data.height > 0) {
        setFrameHeight(Math.ceil(data.height));
        return;
      }
      if (data.type === "yiye-storage-ready") {
        // Target must be "*" for opaque srcDoc origins.
        iframeRef.current?.contentWindow?.postMessage(
          { type: "yiye-storage-init", scope, values: readBag(scope) },
          "*",
        );
        return;
      }
      if (data.type === "yiye-storage-set" && data.key != null && data.value != null) {
        const next = readBag(scope);
        next[data.key] = data.value;
        writeBag(scope, next);
        return;
      }
      if (data.type === "yiye-storage-remove" && data.key != null) {
        const next = readBag(scope);
        delete next[data.key];
        writeBag(scope, next);
        return;
      }
      if (data.type === "yiye-storage-clear") {
        writeBag(scope, {});
      }
    }
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, [scope]);

  if (error) {
    return <div className="empty-preview">{error}</div>;
  }
  if (!srcdoc) {
    return (
      <div className="empty-preview">
        <div className="boot-loading">
          <span className="boot-spinner" aria-hidden="true" />
          加载预览…
        </div>
      </div>
    );
  }

  return (
    <iframe
      ref={iframeRef}
      title={"预览 " + version.label}
      sandbox="allow-scripts allow-forms"
      srcDoc={srcdoc}
      className={frameHeight ? "preview-frame sized" : "preview-frame"}
      style={frameHeight ? { height: frameHeight + "px" } : undefined}
    />
  );
}
