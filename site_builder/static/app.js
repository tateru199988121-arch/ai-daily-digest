(function () {
  "use strict";

  var STORAGE_KEY_KEYWORDS = "ai_daily_tracked_keywords";
  var STORAGE_KEY_TRACKED_ONLY = "ai_daily_tracked_only";
  var STORAGE_KEY_THEME = "ai_daily_theme";
  var STORAGE_KEY_FX = "ai_daily_fx";
  var STORAGE_KEY_BOOKMARKS = "ai_daily_bookmarks";

  var toastTimer = null;

  function pad2(n) {
    return n < 10 ? "0" + n : String(n);
  }

  function showToast(message) {
    var toast = document.getElementById("site-toast");
    if (!toast) {
      return;
    }
    toast.textContent = message;
    toast.classList.add("is-visible");
    if (toastTimer) {
      window.clearTimeout(toastTimer);
    }
    toastTimer = window.setTimeout(function () {
      toast.classList.remove("is-visible");
    }, 2400);
  }

  function copyText(text, successMsg) {
    if (!text) {
      return;
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard
        .writeText(text)
        .then(function () {
          showToast(successMsg || "已複製到剪貼簿");
        })
        .catch(function () {
          fallbackCopy(text, successMsg);
        });
    } else {
      fallbackCopy(text, successMsg);
    }
  }

  function fallbackCopy(text, successMsg) {
    var area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    try {
      document.execCommand("copy");
      showToast(successMsg || "已複製到剪貼簿");
    } catch (_err) {
      showToast("無法自動複製，請手動複製網址");
    }
    document.body.removeChild(area);
  }

  function formatRelativeTime(isoString, nowMs) {
    var parsed = Date.parse(isoString);
    if (isNaN(parsed)) {
      return "";
    }
    var diffSec = Math.floor((nowMs - parsed) / 1000);
    if (diffSec < -300) {
      var futureDate = new Date(parsed);
      return (
        futureDate.getFullYear() +
        "-" +
        pad2(futureDate.getMonth() + 1) +
        "-" +
        pad2(futureDate.getDate()) +
        " " +
        pad2(futureDate.getHours()) +
        ":" +
        pad2(futureDate.getMinutes())
      );
    }
    if (diffSec < 60) {
      return "剛剛";
    }
    var diffMin = Math.floor(diffSec / 60);
    if (diffMin < 60) {
      return diffMin + " 分鐘前";
    }
    var diffHour = Math.floor(diffMin / 60);
    if (diffHour < 24) {
      return diffHour + " 小時前";
    }
    var diffDay = Math.floor(diffHour / 24);
    if (diffDay < 7) {
      return diffDay + " 天前";
    }
    var pastDate = new Date(parsed);
    return (
      pastDate.getFullYear() +
      "-" +
      pad2(pastDate.getMonth() + 1) +
      "-" +
      pad2(pastDate.getDate())
    );
  }

  function updateRelativeTimes() {
    var nowMs = Date.now();
    var nodes = document.querySelectorAll("[data-published-at]");
    for (var i = 0; i < nodes.length; i++) {
      var el = nodes[i];
      var iso = el.getAttribute("data-published-at");
      if (!iso) {
        continue;
      }
      var label = formatRelativeTime(iso, nowMs);
      if (label) {
        el.textContent = label;
      }
    }
  }

  function loadStorage(key, fallback) {
    try {
      var raw = window.localStorage.getItem(key);
      return raw === null ? fallback : raw;
    } catch (_err) {
      return fallback;
    }
  }

  function saveStorage(key, value) {
    try {
      window.localStorage.setItem(key, value);
    } catch (_err) {
      return;
    }
  }

  function loadBookmarks() {
    var raw = loadStorage(STORAGE_KEY_BOOKMARKS, "[]");
    try {
      var parsed = JSON.parse(raw);
      if (Array.isArray(parsed)) {
        return parsed.filter(function (v) {
          return typeof v === "string" && v.length > 0;
        });
      }
    } catch (_err) {
      return [];
    }
    return [];
  }

  function saveBookmarks(list) {
    saveStorage(STORAGE_KEY_BOOKMARKS, JSON.stringify(list));
  }

  function parseKeywordsString(rawText) {
    if (!rawText) {
      return [];
    }
    var parts = rawText.split(/[,，、\s]+/);
    var out = [];
    var seen = {};
    for (var i = 0; i < parts.length; i++) {
      var kw = parts[i].trim();
      if (!kw) {
        continue;
      }
      var lower = kw.toLowerCase();
      if (!seen[lower]) {
        seen[lower] = true;
        out.push(kw);
      }
    }
    return out;
  }

  function loadTrackedKeywords() {
    var raw = loadStorage(STORAGE_KEY_KEYWORDS, "[]");
    try {
      var parsed = JSON.parse(raw);
      if (Array.isArray(parsed)) {
        return parseKeywordsString(parsed.join(","));
      }
    } catch (_err) {
      return parseKeywordsString(raw);
    }
    return [];
  }

  function saveTrackedKeywords(keywords) {
    saveStorage(STORAGE_KEY_KEYWORDS, JSON.stringify(keywords));
  }

  function initThemeToggle() {
    var btn = document.getElementById("theme-toggle");
    var root = document.documentElement;
    var current = loadStorage(STORAGE_KEY_THEME, "aurora");

    function applyTheme(mode) {
      if (mode === "light" || mode === "midnight") {
        root.setAttribute("data-theme", mode);
      } else {
        root.removeAttribute("data-theme");
      }
      if (btn) {
        if (mode === "light") {
          btn.textContent = "☀️";
          btn.title = "目前：潔淨日間（點擊切換賽博極光）";
        } else if (mode === "midnight") {
          btn.textContent = "🌙";
          btn.title = "目前：暮光午夜藍（點擊切換潔淨日間）";
        } else {
          btn.textContent = "🌌";
          btn.title = "目前：賽博極光（點擊切換暮光午夜藍）";
        }
      }
    }

    applyTheme(current);

    if (btn) {
      btn.addEventListener("click", function () {
        if (current === "aurora") {
          current = "midnight";
        } else if (current === "midnight") {
          current = "light";
        } else {
          current = "aurora";
        }
        saveStorage(STORAGE_KEY_THEME, current);
        applyTheme(current);
        var label =
          current === "midnight"
            ? "已切換為暮光午夜藍"
            : current === "light"
              ? "已切換為潔淨日間主題"
              : "已切換為賽博極光主題";
        showToast(label);
      });
    }
  }

  /* ========================================================================
     未來感滑鼠互動光場渲染引擎：
     1. 全頁滑鼠跟隨極光聚光燈 & 座標網格點亮 (--mx, --my)
     2. 卡片邊框磁吸光效 (--cx, --cy) + 3D 微傾斜
     3. Canvas AI 神經節點磁吸連線 + 滑鼠電光粒子拖尾 + 點擊全息脈衝波
     ======================================================================== */
  function initFuturisticFx() {
    var root = document.documentElement;
    var canvas = document.getElementById("fx-canvas");
    var fxBtn = document.getElementById("fx-toggle");
    var reduceMotion =
      window.matchMedia &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    var fxEnabled = loadStorage(STORAGE_KEY_FX, reduceMotion ? "off" : "on") !== "off";

    function syncFxState() {
      root.setAttribute("data-fx", fxEnabled ? "on" : "off");
      if (fxBtn) {
        fxBtn.textContent = fxEnabled ? "✨" : "💤";
        fxBtn.title = fxEnabled
          ? "滑鼠光場特效：開啟（點擊關閉）"
          : "滑鼠光場特效：已關閉（點擊開啟）";
      }
    }

    syncFxState();

    if (fxBtn) {
      fxBtn.addEventListener("click", function () {
        fxEnabled = !fxEnabled;
        saveStorage(STORAGE_KEY_FX, fxEnabled ? "on" : "off");
        syncFxState();
        showToast(fxEnabled ? "✨ 已開啟滑鼠未來光場特效" : "已關閉滑鼠光場特效");
      });
    }

    // 卡片局部磁吸光效 + 3D 微傾斜
    var glowCards = document.querySelectorAll("[data-glow-card]");
    for (var c = 0; c < glowCards.length; c++) {
      (function (card) {
        var isTilt = card.hasAttribute("data-tilt-card");
        card.addEventListener("pointermove", function (ev) {
          if (!fxEnabled) {
            return;
          }
          var rect = card.getBoundingClientRect();
          var x = ev.clientX - rect.left;
          var y = ev.clientY - rect.top;
          card.style.setProperty("--cx", x.toFixed(1) + "px");
          card.style.setProperty("--cy", y.toFixed(1) + "px");
          card.style.setProperty("--glow-op", "1");
          if (isTilt && rect.width > 0 && rect.height > 0) {
            var rx = ((y / rect.height) - 0.5) * -5.5;
            var ry = ((x / rect.width) - 0.5) * 5.5;
            card.style.transform =
              "perspective(900px) rotateX(" +
              rx.toFixed(2) +
              "deg) rotateY(" +
              ry.toFixed(2) +
              "deg) translateY(-3px)";
          }
        });
        card.addEventListener("pointerleave", function () {
          card.style.setProperty("--glow-op", "0");
          if (isTilt) {
            card.style.transform = "";
          }
        });
      })(glowCards[c]);
    }

    if (!canvas || !canvas.getContext) {
      return;
    }
    var ctx = canvas.getContext("2d");
    var width = 0;
    var height = 0;
    var dpr = Math.min(window.devicePixelRatio || 1, 2);

    var pointer = {
      x: window.innerWidth * 0.5,
      y: window.innerHeight * 0.3,
      active: false,
      vx: 0,
      vy: 0,
    };

    var nodes = [];
    var sparks = [];
    var trail = [];
    var ripples = [];

    function resize() {
      width = window.innerWidth;
      height = window.innerHeight;
      canvas.width = Math.floor(width * dpr);
      canvas.height = Math.floor(height * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

      var targetCount = Math.max(28, Math.min(68, Math.floor((width * height) / 24000)));
      if (nodes.length === 0) {
        for (var i = 0; i < targetCount; i++) {
          nodes.push({
            x: Math.random() * width,
            y: Math.random() * height,
            vx: (Math.random() - 0.5) * 0.42,
            vy: (Math.random() - 0.5) * 0.42,
            r: 1.2 + Math.random() * 1.8,
            hue: Math.random() < 0.55 ? 195 : Math.random() < 0.75 ? 270 : 215,
          });
        }
      }
    }

    resize();
    window.addEventListener("resize", resize);

    window.addEventListener(
      "pointermove",
      function (ev) {
        var nx = ev.clientX;
        var ny = ev.clientY;
        pointer.vx = nx - pointer.x;
        pointer.vy = ny - pointer.y;
        pointer.x = nx;
        pointer.y = ny;
        pointer.active = true;

        root.style.setProperty("--mx", nx.toFixed(1) + "px");
        root.style.setProperty("--my", ny.toFixed(1) + "px");

        if (!fxEnabled) {
          return;
        }
        trail.push({ x: nx, y: ny, life: 1 });
        if (trail.length > 26) {
          trail.shift();
        }
        var speed = Math.hypot(pointer.vx, pointer.vy);
        var spawnCount = speed > 14 ? 3 : speed > 4 ? 2 : 1;
        for (var s = 0; s < spawnCount; s++) {
          var angle = Math.random() * Math.PI * 2;
          var mag = 0.35 + Math.random() * 1.4;
          sparks.push({
            x: nx + (Math.random() - 0.5) * 8,
            y: ny + (Math.random() - 0.5) * 8,
            vx: Math.cos(angle) * mag + pointer.vx * 0.06,
            vy: Math.sin(angle) * mag + pointer.vy * 0.06,
            r: 1 + Math.random() * 2.2,
            life: 1,
            decay: 0.022 + Math.random() * 0.02,
            hue: 185 + Math.random() * 100,
          });
        }
        if (sparks.length > 110) {
          sparks.splice(0, sparks.length - 110);
        }
      },
      { passive: true }
    );

    window.addEventListener("pointerdown", function (ev) {
      if (!fxEnabled) {
        return;
      }
      ripples.push({
        x: ev.clientX,
        y: ev.clientY,
        r: 8,
        maxR: 150,
        alpha: 0.72,
      });
      for (var k = 0; k < 14; k++) {
        var a = (Math.PI * 2 * k) / 14 + Math.random() * 0.2;
        var sp = 1.6 + Math.random() * 2.4;
        sparks.push({
          x: ev.clientX,
          y: ev.clientY,
          vx: Math.cos(a) * sp,
          vy: Math.sin(a) * sp,
          r: 1.4 + Math.random() * 2,
          life: 1,
          decay: 0.026,
          hue: 190 + (k % 3) * 42,
        });
      }
    });

    window.addEventListener("pointerleave", function () {
      pointer.active = false;
    });

    var rafId = null;

    function tick() {
      rafId = window.requestAnimationFrame(tick);
      if (document.hidden) {
        return;
      }
      ctx.clearRect(0, 0, width, height);
      if (!fxEnabled) {
        return;
      }

      var isLight = root.getAttribute("data-theme") === "light";
      var lineAlphaBoost = isLight ? 0.55 : 1;

      // 1. 游標流動極光光暈與絲帶軌跡
      if (trail.length > 1) {
        for (var t = 1; t < trail.length; t++) {
          var p0 = trail[t - 1];
          var p1 = trail[t];
          p0.life -= 0.045;
          var frac = t / trail.length;
          var alpha = Math.max(0, Math.min(1, p1.life)) * frac * 0.42 * lineAlphaBoost;
          if (alpha > 0.01) {
            ctx.beginPath();
            ctx.moveTo(p0.x, p0.y);
            ctx.lineTo(p1.x, p1.y);
            ctx.strokeStyle =
              "hsla(" + (192 + frac * 78) + ", 95%, 66%, " + alpha.toFixed(3) + ")";
            ctx.lineWidth = 1.2 + frac * 4.5;
            ctx.lineCap = "round";
            ctx.stroke();
          }
        }
        trail = trail.filter(function (pt) {
          return pt.life > 0.04;
        });
      }

      if (pointer.active) {
        var orb = ctx.createRadialGradient(
          pointer.x,
          pointer.y,
          2,
          pointer.x,
          pointer.y,
          120
        );
        orb.addColorStop(0, isLight ? "rgba(37, 99, 235, 0.22)" : "rgba(56, 189, 248, 0.28)");
        orb.addColorStop(0.5, isLight ? "rgba(124, 58, 237, 0.09)" : "rgba(168, 85, 247, 0.14)");
        orb.addColorStop(1, "rgba(0, 0, 0, 0)");
        ctx.fillStyle = orb;
        ctx.beginPath();
        ctx.arc(pointer.x, pointer.y, 120, 0, Math.PI * 2);
        ctx.fill();
      }

      // 2. 神經節點移動、滑鼠磁吸與連線
      for (var i = 0; i < nodes.length; i++) {
        var n = nodes[i];
        n.x += n.vx;
        n.y += n.vy;

        if (n.x < 0 || n.x > width) n.vx *= -1;
        if (n.y < 0 || n.y > height) n.vy *= -1;

        var dxm = pointer.x - n.x;
        var dym = pointer.y - n.y;
        var distM = Math.hypot(dxm, dym);

        if (pointer.active && distM < 210 && distM > 1) {
          // 靠近游標時柔和磁吸並畫出電光連線
          var pull = (1 - distM / 210) * 0.025;
          n.vx += (dxm / distM) * pull;
          n.vy += (dym / distM) * pull;
          var mAlpha = (1 - distM / 210) * 0.5 * lineAlphaBoost;
          ctx.beginPath();
          ctx.moveTo(n.x, n.y);
          ctx.lineTo(pointer.x, pointer.y);
          ctx.strokeStyle =
            "hsla(" + n.hue + ", 92%, 68%, " + mAlpha.toFixed(3) + ")";
          ctx.lineWidth = 1.1;
          ctx.stroke();
        }

        // 輕微阻尼保持流暢
        n.vx *= 0.992;
        n.vy *= 0.992;

        // 節點之間鄰近連線
        for (var j = i + 1; j < nodes.length; j++) {
          var m = nodes[j];
          var d = Math.hypot(n.x - m.x, n.y - m.y);
          if (d < 125) {
            var a = (1 - d / 125) * 0.16 * lineAlphaBoost;
            ctx.beginPath();
            ctx.moveTo(n.x, n.y);
            ctx.lineTo(m.x, m.y);
            ctx.strokeStyle = "rgba(125, 211, 252, " + a.toFixed(3) + ")";
            ctx.lineWidth = 0.75;
            ctx.stroke();
          }
        }

        var glowR = pointer.active && distM < 170 ? n.r * 1.65 : n.r;
        ctx.beginPath();
        ctx.arc(n.x, n.y, glowR, 0, Math.PI * 2);
        ctx.fillStyle =
          "hsla(" +
          n.hue +
          ", 95%, " +
          (isLight ? "48%" : "72%") +
          ", " +
          (pointer.active && distM < 170 ? 0.9 : 0.42) +
          ")";
        ctx.fill();
      }

      // 3. 游標星塵電光粒子
      for (var sp = sparks.length - 1; sp >= 0; sp--) {
        var s = sparks[sp];
        s.x += s.vx;
        s.y += s.vy;
        s.vx *= 0.96;
        s.vy *= 0.96;
        s.life -= s.decay;
        if (s.life <= 0) {
          sparks.splice(sp, 1);
          continue;
        }
        ctx.beginPath();
        ctx.arc(s.x, s.y, s.r * s.life, 0, Math.PI * 2);
        ctx.fillStyle =
          "hsla(" +
          s.hue +
          ", 98%, " +
          (isLight ? "52%" : "74%") +
          ", " +
          (s.life * 0.85).toFixed(3) +
          ")";
        ctx.fill();
      }

      // 4. 點擊全息脈衝衝擊波
      for (var rp = ripples.length - 1; rp >= 0; rp--) {
        var r = ripples[rp];
        r.r += 5.5;
        r.alpha *= 0.93;
        if (r.r > r.maxR || r.alpha < 0.02) {
          ripples.splice(rp, 1);
          continue;
        }
        ctx.beginPath();
        ctx.arc(r.x, r.y, r.r, 0, Math.PI * 2);
        ctx.strokeStyle =
          "rgba(56, 189, 248, " + (r.alpha * lineAlphaBoost).toFixed(3) + ")";
        ctx.lineWidth = 1.6;
        ctx.stroke();
      }
    }

    if (!rafId) {
      tick();
    }
  }

  function initSubscribeModal() {
    var modal = document.getElementById("subscribe-modal");
    if (!modal) {
      return;
    }
    var openers = document.querySelectorAll("[data-open-subscribe]");
    var closers = modal.querySelectorAll("[data-close-modal]");
    var copyBtns = document.querySelectorAll("[data-copy-feed]");

    function openModal() {
      modal.classList.remove("is-hidden");
    }

    function closeModal() {
      modal.classList.add("is-hidden");
    }

    for (var i = 0; i < openers.length; i++) {
      openers[i].addEventListener("click", openModal);
    }
    for (var j = 0; j < closers.length; j++) {
      closers[j].addEventListener("click", closeModal);
    }
    modal.addEventListener("click", function (event) {
      if (event.target === modal) {
        closeModal();
      }
    });
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && !modal.classList.contains("is-hidden")) {
        closeModal();
      }
    });

    for (var k = 0; k < copyBtns.length; k++) {
      copyBtns[k].addEventListener("click", function () {
        var rel = this.getAttribute("data-copy-feed") || "";
        var fullUrl = rel;
        try {
          fullUrl = new URL(rel, window.location.href).href;
        } catch (_err) {
          fullUrl = rel;
        }
        copyText(fullUrl, "已複製訂閱網址：" + rel);
      });
    }
  }

  function initCardActions(onBookmarkChange) {
    var bookmarks = loadBookmarks();

    function syncBookmarkButtons() {
      var btns = document.querySelectorAll("[data-bookmark-url]");
      for (var i = 0; i < btns.length; i++) {
        var btn = btns[i];
        var url = btn.getAttribute("data-bookmark-url") || "";
        var active = bookmarks.indexOf(url) !== -1;
        btn.classList.toggle("is-bookmarked", active);
        btn.setAttribute("aria-pressed", active ? "true" : "false");
        btn.textContent = active ? "★ 已收藏" : "☆ 收藏";
      }
    }

    document.addEventListener("click", function (event) {
      var target = event.target;
      if (!target || !target.closest) {
        return;
      }
      var copyBtn = target.closest("[data-copy-url]");
      if (copyBtn) {
        var urlToCopy = copyBtn.getAttribute("data-copy-url") || "";
        copyText(urlToCopy, "已複製原文連結");
        return;
      }
      var bmBtn = target.closest("[data-bookmark-url]");
      if (bmBtn) {
        var bmUrl = bmBtn.getAttribute("data-bookmark-url") || "";
        if (!bmUrl) {
          return;
        }
        var idx = bookmarks.indexOf(bmUrl);
        if (idx === -1) {
          bookmarks.push(bmUrl);
          showToast("已加入收藏");
        } else {
          bookmarks.splice(idx, 1);
          showToast("已取消收藏");
        }
        saveBookmarks(bookmarks);
        syncBookmarkButtons();
        if (typeof onBookmarkChange === "function") {
          onBookmarkChange(bookmarks);
        }
      }
    });

    syncBookmarkButtons();
    return function () {
      return bookmarks;
    };
  }

  function initFeedPage(getBookmarks) {
    var feedRoot = document.querySelector("[data-feed-page]");
    if (!feedRoot) {
      return null;
    }

    var filterButtons = feedRoot.querySelectorAll("[data-filter-category]");
    var searchInput = document.getElementById("feed-search-input");
    var sourceSelect = document.getElementById("source-filter");
    var importantOnlyBtn = document.getElementById("important-only-toggle");
    var bookmarksOnlyBtn = document.getElementById("bookmarks-only-toggle");
    var trackerForm = document.getElementById("tracker-form");
    var trackerInput = document.getElementById("tracker-input");
    var trackedTagsContainer = document.getElementById("tracked-tags");
    var trackedOnlyBtn = document.getElementById("tracked-only-toggle");
    var feedStatus = document.getElementById("feed-status");
    var emptyState = document.getElementById("feed-empty");
    var resetBtn = document.getElementById("feed-reset-btn");
    var checkLiveBtn = document.getElementById("check-live-btn");
    var liveBanner = document.getElementById("live-update-banner");
    var liveBannerText = document.getElementById("live-update-text");
    var liveReloadBtn = document.getElementById("live-reload-btn");
    var items = feedRoot.querySelectorAll(".feed-item");
    var groups = feedRoot.querySelectorAll(".timeline-group");

    var activeCategory = "ALL";
    var activeSource = "ALL";
    var importantOnly = false;
    var bookmarksOnly = false;
    var trackedKeywords = loadTrackedKeywords();
    var trackedOnly = loadStorage(STORAGE_KEY_TRACKED_ONLY, "0") === "1";

    var params = new URLSearchParams(window.location.search);
    var queryKw = params.get("kw");
    if (queryKw && trackerInput) {
      trackerInput.value = queryKw;
    }

    function addKeywordsFromText(text) {
      var incoming = parseKeywordsString(text);
      if (incoming.length === 0) {
        return false;
      }
      var existingLower = {};
      for (var i = 0; i < trackedKeywords.length; i++) {
        existingLower[trackedKeywords[i].toLowerCase()] = true;
      }
      var changed = false;
      for (var j = 0; j < incoming.length; j++) {
        var key = incoming[j].toLowerCase();
        if (!existingLower[key]) {
          existingLower[key] = true;
          trackedKeywords.push(incoming[j]);
          changed = true;
        }
      }
      if (changed) {
        saveTrackedKeywords(trackedKeywords);
      }
      return changed;
    }

    function removeKeyword(targetKw) {
      var targetLower = targetKw.toLowerCase();
      var next = [];
      for (var i = 0; i < trackedKeywords.length; i++) {
        if (trackedKeywords[i].toLowerCase() !== targetLower) {
          next.push(trackedKeywords[i]);
        }
      }
      trackedKeywords = next;
      saveTrackedKeywords(trackedKeywords);
      renderTrackedTags();
      applyFilters();
    }

    function renderTrackedTags() {
      if (!trackedTagsContainer) {
        return;
      }
      while (trackedTagsContainer.firstChild) {
        trackedTagsContainer.removeChild(trackedTagsContainer.firstChild);
      }
      if (trackedKeywords.length === 0) {
        var hint = document.createElement("span");
        hint.className = "feed-status";
        hint.textContent = "尚未追蹤關鍵字（輸入後按 Enter 或點「加入」即會自動儲存）";
        trackedTagsContainer.appendChild(hint);
        return;
      }
      for (var i = 0; i < trackedKeywords.length; i++) {
        var kw = trackedKeywords[i];
        var pill = document.createElement("span");
        pill.className = "tracked-tag";

        var text = document.createElement("span");
        text.textContent = "★ " + kw;
        pill.appendChild(text);

        var removeBtn = document.createElement("button");
        removeBtn.type = "button";
        removeBtn.className = "tracked-tag-remove";
        removeBtn.setAttribute("aria-label", "移除追蹤 " + kw);
        removeBtn.textContent = "×";
        removeBtn.addEventListener(
          "click",
          (function (keyword) {
            return function () {
              removeKeyword(keyword);
            };
          })(kw)
        );
        pill.appendChild(removeBtn);
        trackedTagsContainer.appendChild(pill);
      }
    }

    function getMatchedKeywords(searchText, activeKeywords) {
      var hits = [];
      for (var i = 0; i < activeKeywords.length; i++) {
        var kw = activeKeywords[i];
        if (searchText.indexOf(kw.toLowerCase()) !== -1) {
          hits.push(kw);
        }
      }
      return hits;
    }

    function applyFilters() {
      var previewKeywords = trackerInput
        ? parseKeywordsString(trackerInput.value)
        : [];
      var effectiveKeywords = trackedKeywords.slice();
      for (var p = 0; p < previewKeywords.length; p++) {
        var candidate = previewKeywords[p];
        var exists = false;
        for (var e = 0; e < effectiveKeywords.length; e++) {
          if (effectiveKeywords[e].toLowerCase() === candidate.toLowerCase()) {
            exists = true;
            break;
          }
        }
        if (!exists) {
          effectiveKeywords.push(candidate);
        }
      }

      var searchTerms = searchInput
        ? parseKeywordsString(searchInput.value).map(function (t) {
            return t.toLowerCase();
          })
        : [];
      var currentBookmarks = getBookmarks ? getBookmarks() : [];

      var totalCount = items.length;
      var visibleCount = 0;
      var trackedHitCount = 0;
      var bookmarkedCount = 0;

      for (var i = 0; i < items.length; i++) {
        var item = items[i];
        var itemCategory = item.getAttribute("data-category") || "";
        var itemSource = item.getAttribute("data-source") || "";
        var itemScore = parseInt(item.getAttribute("data-score") || "0", 10) || 0;
        var itemUrl = item.getAttribute("data-url") || "";
        var searchText = (item.getAttribute("data-search-text") || "").toLowerCase();
        var hits = getMatchedKeywords(searchText, effectiveKeywords);
        var isTrackedHit = hits.length > 0;
        var isBookmarked = itemUrl && currentBookmarks.indexOf(itemUrl) !== -1;

        if (isBookmarked) {
          bookmarkedCount += 1;
        }

        if (isTrackedHit) {
          trackedHitCount += 1;
          item.classList.add("is-tracked");
          var hitBadge = item.querySelector(".track-hit-badge");
          if (hitBadge) {
            hitBadge.textContent = "★ 追蹤命中：" + hits.join("、");
          }
        } else {
          item.classList.remove("is-tracked");
        }

        var searchMatch = true;
        for (var s = 0; s < searchTerms.length; s++) {
          if (searchText.indexOf(searchTerms[s]) === -1) {
            searchMatch = false;
            break;
          }
        }

        var categoryMatch =
          activeCategory === "ALL" || itemCategory === activeCategory;
        var sourceMatch =
          activeSource === "ALL" || itemSource === activeSource;
        var importantMatch = !importantOnly || itemScore >= 8;
        var bookmarkMatch = !bookmarksOnly || isBookmarked;
        var trackMatch = !trackedOnly || isTrackedHit;

        if (
          categoryMatch &&
          sourceMatch &&
          importantMatch &&
          bookmarkMatch &&
          trackMatch &&
          searchMatch
        ) {
          item.classList.remove("is-hidden");
          visibleCount += 1;
        } else {
          item.classList.add("is-hidden");
        }
      }

      for (var g = 0; g < groups.length; g++) {
        var group = groups[g];
        var visibleInGroup = group.querySelectorAll(".feed-item:not(.is-hidden)").length;
        if (visibleInGroup === 0) {
          group.classList.add("is-hidden");
        } else {
          group.classList.remove("is-hidden");
        }
      }

      if (trackedOnlyBtn) {
        trackedOnlyBtn.classList.toggle("is-active", trackedOnly);
        trackedOnlyBtn.setAttribute("aria-pressed", trackedOnly ? "true" : "false");
        trackedOnlyBtn.textContent = "★ 只看追蹤的 (" + trackedHitCount + ")";
      }

      if (importantOnlyBtn) {
        importantOnlyBtn.classList.toggle("is-active", importantOnly);
        importantOnlyBtn.setAttribute("aria-pressed", importantOnly ? "true" : "false");
      }

      if (bookmarksOnlyBtn) {
        bookmarksOnlyBtn.classList.toggle("is-active", bookmarksOnly);
        bookmarksOnlyBtn.setAttribute("aria-pressed", bookmarksOnly ? "true" : "false");
        bookmarksOnlyBtn.textContent = "🔖 收藏 (" + bookmarkedCount + ")";
      }

      if (feedStatus) {
        feedStatus.textContent =
          "顯示 " +
          visibleCount +
          " / " +
          totalCount +
          " 則快訊" +
          (effectiveKeywords.length > 0 ? " · 命中追蹤 " + trackedHitCount + " 則" : "");
      }

      if (emptyState) {
        emptyState.classList.toggle("is-hidden", visibleCount > 0 || totalCount === 0);
      }
    }

    for (var b = 0; b < filterButtons.length; b++) {
      filterButtons[b].addEventListener("click", function () {
        activeCategory = this.getAttribute("data-filter-category") || "ALL";
        for (var k = 0; k < filterButtons.length; k++) {
          var isSelected = filterButtons[k] === this;
          filterButtons[k].classList.toggle("is-active", isSelected);
          filterButtons[k].setAttribute("aria-pressed", isSelected ? "true" : "false");
        }
        applyFilters();
      });
    }

    if (searchInput) {
      searchInput.addEventListener("input", applyFilters);
    }

    if (sourceSelect) {
      sourceSelect.addEventListener("change", function () {
        activeSource = this.value || "ALL";
        applyFilters();
      });
    }

    if (importantOnlyBtn) {
      importantOnlyBtn.addEventListener("click", function () {
        importantOnly = !importantOnly;
        applyFilters();
      });
    }

    if (bookmarksOnlyBtn) {
      bookmarksOnlyBtn.addEventListener("click", function () {
        bookmarksOnly = !bookmarksOnly;
        applyFilters();
      });
    }

    if (trackerForm && trackerInput) {
      trackerForm.addEventListener("submit", function (event) {
        event.preventDefault();
        addKeywordsFromText(trackerInput.value);
        trackerInput.value = "";
        renderTrackedTags();
        applyFilters();
      });

      trackerInput.addEventListener("input", function () {
        applyFilters();
      });
    }

    if (trackedOnlyBtn) {
      trackedOnlyBtn.addEventListener("click", function () {
        if (trackerInput && trackerInput.value.trim()) {
          addKeywordsFromText(trackerInput.value);
          trackerInput.value = "";
          renderTrackedTags();
        }
        trackedOnly = !trackedOnly;
        saveStorage(STORAGE_KEY_TRACKED_ONLY, trackedOnly ? "1" : "0");
        applyFilters();
      });
    }

    if (resetBtn) {
      resetBtn.addEventListener("click", function () {
        activeCategory = "ALL";
        activeSource = "ALL";
        importantOnly = false;
        bookmarksOnly = false;
        trackedOnly = false;
        saveStorage(STORAGE_KEY_TRACKED_ONLY, "0");
        if (trackerInput) {
          trackerInput.value = "";
        }
        if (searchInput) {
          searchInput.value = "";
        }
        if (sourceSelect) {
          sourceSelect.value = "ALL";
        }
        for (var k = 0; k < filterButtons.length; k++) {
          var isAll = filterButtons[k].getAttribute("data-filter-category") === "ALL";
          filterButtons[k].classList.toggle("is-active", isAll);
          filterButtons[k].setAttribute("aria-pressed", isAll ? "true" : "false");
        }
        applyFilters();
      });
    }

    // 即時檢查 feed.json 是否有更新（僅在 http/https 下啟用，離線 file:// 自動略過）
    var currentUpdated = feedRoot.getAttribute("data-feed-updated") || "";
    var feedJsonUrl = feedRoot.getAttribute("data-feed-json") || "feed.json";
    var knownUrls = {};
    for (var u = 0; u < items.length; u++) {
      var itemUrl = items[u].getAttribute("data-url");
      if (itemUrl) {
        knownUrls[itemUrl] = true;
      }
    }

    function checkLiveUpdates(manual) {
      if (window.location.protocol !== "http:" && window.location.protocol !== "https:") {
        if (manual) {
          showToast("離線檔案模式不支援自動輪詢，請透過伺服器或公開網址開啟");
        }
        return;
      }
      if (!window.fetch) {
        return;
      }
      var sep = feedJsonUrl.indexOf("?") === -1 ? "?" : "&";
      window
        .fetch(feedJsonUrl + sep + "_t=" + Date.now(), { cache: "no-store" })
        .then(function (resp) {
          if (!resp.ok) {
            throw new Error("HTTP " + resp.status);
          }
          return resp.json();
        })
        .then(function (data) {
          var remoteItems = Array.isArray(data.items) ? data.items : [];
          var remoteUpdated =
            (data._ai_daily && data._ai_daily.updated_at) || "";
          var newCount = 0;
          for (var i = 0; i < remoteItems.length; i++) {
            var rUrl = remoteItems[i] && remoteItems[i].url;
            if (rUrl && !knownUrls[rUrl]) {
              newCount += 1;
            }
          }
          if (newCount > 0 || (remoteUpdated && currentUpdated && remoteUpdated > currentUpdated)) {
            if (liveBanner && liveBannerText) {
              liveBannerText.textContent =
                newCount > 0
                  ? "⚡ 偵測到 " + newCount + " 則最新 AI 快訊！"
                  : "⚡ 快訊資料已更新！";
              liveBanner.classList.remove("is-hidden");
            }
            if (manual) {
              showToast("發現最新快訊，點擊上方按鈕即可載入");
            }
          } else if (manual) {
            showToast("目前已是最新快訊");
          }
        })
        .catch(function () {
          if (manual) {
            showToast("暫時無法取得最新 feed.json");
          }
        });
    }

    if (checkLiveBtn) {
      checkLiveBtn.addEventListener("click", function () {
        checkLiveUpdates(true);
      });
    }
    if (liveReloadBtn) {
      liveReloadBtn.addEventListener("click", function () {
        window.location.reload();
      });
    }
    if (window.location.protocol === "http:" || window.location.protocol === "https:") {
      window.setInterval(function () {
        checkLiveUpdates(false);
      }, 60000);
    }

    renderTrackedTags();
    applyFilters();
    return applyFilters;
  }

  function initPodcastPlayers() {
    var players = document.querySelectorAll("[data-podcast-player]");
    var speeds = [1.0, 1.25, 1.5, 1.75];

    function fmtClock(sec) {
      if (!isFinite(sec) || sec < 0) return "0:00";
      var total = Math.floor(sec);
      var m = Math.floor(total / 60);
      var s = total % 60;
      return m + ":" + pad2(s);
    }

    for (var i = 0; i < players.length; i++) {
      (function (card) {
        var audio = card.querySelector("[data-pod-audio]");
        var playBtn = card.querySelector("[data-pod-play]");
        var seek = card.querySelector("[data-pod-seek]");
        var curEl = card.querySelector("[data-pod-current]");
        var durEl = card.querySelector("[data-pod-duration]");
        var speedBtn = card.querySelector("[data-pod-speed]");
        var skipBtns = card.querySelectorAll("[data-pod-skip]");
        var langBtns = card.querySelectorAll("[data-pod-lang]");
        var titleEl = card.querySelector("[data-pod-title-el]");
        var metaEl = card.querySelector("[data-pod-meta-label]");
        var dlEl = card.querySelector("[data-pod-download]");
        var spotifyEl = card.querySelector("[data-pod-link-spotify]");
        var appleEl = card.querySelector("[data-pod-link-apple]");
        var pocketEl = card.querySelector("[data-pod-link-pocket]");
        var rssEl = card.querySelector("[data-pod-link-rss]");
        var transcripts = card.querySelectorAll("[data-pod-transcript]");
        if (!audio || !playBtn) return;

        var speedIdx = 0;

        for (var l = 0; l < langBtns.length; l++) {
          langBtns[l].addEventListener("click", function () {
            var lang = this.getAttribute("data-pod-lang") || "";
            var src = this.getAttribute("data-pod-src") || "";
            var newTitle = this.getAttribute("data-pod-title") || "";
            var newMeta = this.getAttribute("data-pod-meta") || "";
            var newDur = this.getAttribute("data-pod-dur") || "0:00";
            var newSpotify = this.getAttribute("data-pod-spotify") || "";
            var newApple = this.getAttribute("data-pod-apple") || "";
            var newPocket = this.getAttribute("data-pod-pocket") || "";
            var newRss = this.getAttribute("data-pod-rss") || "";
            var wasPlaying = !audio.paused && !audio.ended;

            for (var x = 0; x < langBtns.length; x++) {
              langBtns[x].classList.toggle("is-active", langBtns[x] === this);
            }
            for (var y = 0; y < transcripts.length; y++) {
              var match = transcripts[y].getAttribute("data-pod-transcript") === lang;
              transcripts[y].classList.toggle("is-hidden", !match);
            }
            if (titleEl && newTitle) titleEl.textContent = newTitle;
            if (metaEl && newMeta) metaEl.textContent = newMeta;
            if (durEl) durEl.textContent = newDur;
            if (curEl) curEl.textContent = "0:00";
            if (seek) seek.value = "0";
            if (dlEl && src) dlEl.setAttribute("href", src);
            if (spotifyEl && newSpotify) spotifyEl.setAttribute("href", newSpotify);
            if (appleEl && newApple) appleEl.setAttribute("href", newApple);
            if (pocketEl && newPocket) pocketEl.setAttribute("href", newPocket);
            if (rssEl && newRss) rssEl.setAttribute("href", newRss);

            if (src) {
              audio.pause();
              audio.setAttribute("src", src);
              audio.load();
              audio.playbackRate = speeds[speedIdx];
              if (wasPlaying) {
                var p = audio.play();
                if (p && p.catch) p.catch(function () {});
              }
            }
            showToast("已切換 Podcast 語言：" + this.textContent);
          });
        }

        // 單集 RSS 的其他語言連結沿用播放器的切換流程。
        var requestedLang = new URLSearchParams(window.location.search).get("lang");
        for (var i = 0; i < langBtns.length; i++) {
          if (langBtns[i].getAttribute("data-pod-lang") === requestedLang &&
              !langBtns[i].classList.contains("is-active")) {
            langBtns[i].click();
            break;
          }
        }

        function syncPlayUI() {
          var playing = !audio.paused && !audio.ended;
          card.classList.toggle("is-playing", playing);
          playBtn.textContent = playing ? "⏸" : "▶";
        }

        playBtn.addEventListener("click", function () {
          if (audio.paused) {
            var p = audio.play();
            if (p && p.catch) {
              p.catch(function () {
                showToast("瀏覽器阻擋播放或音檔載入中，請再按一次");
              });
            }
          } else {
            audio.pause();
          }
        });

        audio.addEventListener("play", syncPlayUI);
        audio.addEventListener("pause", syncPlayUI);
        audio.addEventListener("ended", syncPlayUI);

        audio.addEventListener("loadedmetadata", function () {
          if (durEl && isFinite(audio.duration)) {
            durEl.textContent = fmtClock(audio.duration);
          }
        });

        audio.addEventListener("timeupdate", function () {
          if (curEl) curEl.textContent = fmtClock(audio.currentTime);
          if (seek && isFinite(audio.duration) && audio.duration > 0) {
            seek.value = ((audio.currentTime / audio.duration) * 100).toFixed(1);
          }
        });

        if (seek) {
          seek.addEventListener("input", function () {
            if (isFinite(audio.duration) && audio.duration > 0) {
              audio.currentTime = (parseFloat(seek.value) / 100) * audio.duration;
            }
          });
        }

        if (speedBtn) {
          speedBtn.addEventListener("click", function () {
            speedIdx = (speedIdx + 1) % speeds.length;
            audio.playbackRate = speeds[speedIdx];
            speedBtn.textContent = speeds[speedIdx].toFixed(2).replace(/\.00$/, ".0") + "x";
            showToast("播放速度：" + speedBtn.textContent);
          });
        }

        for (var j = 0; j < skipBtns.length; j++) {
          skipBtns[j].addEventListener("click", function () {
            var delta = parseFloat(this.getAttribute("data-pod-skip") || "0");
            if (isFinite(audio.duration)) {
              audio.currentTime = Math.max(
                0,
                Math.min(audio.duration, audio.currentTime + delta)
              );
            }
          });
        }
      })(players[i]);
    }
  }

  function initHomeLiveWire() {
    var section = document.querySelector("[data-home-live-wire]");
    if (!section || !window.fetch) {
      return;
    }
    var grid = section.querySelector("[data-live-wire-grid]");
    var updatedEl = section.querySelector("[data-live-wire-updated]");
    var refreshBtn = section.querySelector("[data-live-wire-refresh]");
    var catBtns = section.querySelectorAll("[data-live-cat]");
    var heroUpdatedEl = document.querySelector("[data-home-updated-label]");
    var tickerTrack = document.querySelector(".ticker-track");
    if (!grid) {
      return;
    }

    var currentCat = "all";
    var cachedItems = [];

    function fmtTaipei(isoStr) {
      if (!isoStr) return "";
      var d = new Date(isoStr);
      if (isNaN(d.getTime())) return "";
      var utcMs = d.getTime() + d.getTimezoneOffset() * 60000;
      var tp = new Date(utcMs + 8 * 3600000);
      return (
        tp.getFullYear() +
        "-" +
        pad2(tp.getMonth() + 1) +
        "-" +
        pad2(tp.getDate()) +
        " " +
        pad2(tp.getHours()) +
        ":" +
        pad2(tp.getMinutes())
      );
    }

    function fmtRel(isoStr) {
      if (!isoStr) return "";
      var d = new Date(isoStr);
      if (isNaN(d.getTime())) return "";
      var diffSec = Math.floor((Date.now() - d.getTime()) / 1000);
      if (diffSec < 60) return "剛剛";
      var diffMin = Math.floor(diffSec / 60);
      if (diffMin < 60) return diffMin + " 分鐘前";
      var diffHr = Math.floor(diffMin / 60);
      if (diffHr < 24) return diffHr + " 小時前";
      return Math.floor(diffHr / 24) + " 天前";
    }

    function updateTicker(items) {
      if (!tickerTrack || !items.length) return;
      var top = items.slice(0, 6);
      var frag = document.createDocumentFragment();
      for (var pass = 0; pass < 2; pass++) {
        for (var i = 0; i < top.length; i++) {
          var it = top[i];
          var meta = it._ai_daily || {};
          var a = document.createElement("a");
          a.className = "ticker-item";
          a.href = it.url || "#";
          a.target = "_blank";
          a.rel = "noopener noreferrer";

          var srcSpan = document.createElement("span");
          srcSpan.className = "ticker-src";
          srcSpan.textContent = fmtRel(it.date_published) || meta.source || "AI";
          a.appendChild(srcSpan);

          if (meta.score > 0) {
            var scSpan = document.createElement("span");
            scSpan.className = "ticker-score";
            scSpan.textContent = meta.score + "/10";
            a.appendChild(scSpan);
          }

          var tSpan = document.createElement("span");
          tSpan.className = "ticker-title";
          tSpan.textContent = it.title || "";
          a.appendChild(tSpan);
          frag.appendChild(a);
        }
      }
      tickerTrack.innerHTML = "";
      tickerTrack.appendChild(frag);
    }

    function renderGrid() {
      var list = cachedItems.filter(function (it) {
        if (currentCat === "all") return true;
        var cat = (it._ai_daily && it._ai_daily.category) || "";
        return cat === currentCat;
      });
      var top = list.slice(0, 12);
      grid.innerHTML = "";
      if (!top.length) {
        var empty = document.createElement("div");
        empty.className = "empty-state";
        empty.textContent = "目前這個分類暫無最新快訊，可切換「全部最新」查看。";
        grid.appendChild(empty);
        return;
      }
      var frag = document.createDocumentFragment();
      for (var i = 0; i < top.length; i++) {
        var it = top[i];
        var meta = it._ai_daily || {};
        var card = document.createElement("article");
        card.className = "live-wire-card";

        var head = document.createElement("div");
        head.className = "live-wire-card-head";

        var badge = document.createElement("span");
        badge.className = "badge";
        badge.textContent = meta.category || "AI";
        head.appendChild(badge);

        if (meta.score > 0) {
          var score = document.createElement("span");
          score.className = "live-wire-score";
          score.textContent = meta.score + "/10";
          head.appendChild(score);
        }

        var rel = document.createElement("span");
        rel.className = "live-wire-time";
        rel.textContent = fmtRel(it.date_published);
        rel.title = fmtTaipei(it.date_published);
        head.appendChild(rel);
        card.appendChild(head);

        var h3 = document.createElement("h3");
        h3.className = "live-wire-card-title";
        var link = document.createElement("a");
        link.href = it.url || "#";
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        link.textContent = it.title || "（無標題）";
        h3.appendChild(link);
        card.appendChild(h3);

        if (it.content_text) {
          var p = document.createElement("p");
          p.className = "live-wire-card-summary";
          p.textContent = it.content_text;
          card.appendChild(p);
        }

        var foot = document.createElement("div");
        foot.className = "live-wire-card-foot";
        var src = document.createElement("span");
        src.className = "source-tag";
        src.textContent = meta.source || "AI 來源";
        foot.appendChild(src);

        var orig = document.createElement("a");
        orig.className = "origin-link";
        orig.href = it.url || "#";
        orig.target = "_blank";
        orig.rel = "noopener noreferrer";
        orig.textContent = "閱讀原文 ↗";
        foot.appendChild(orig);
        card.appendChild(foot);

        frag.appendChild(card);
      }
      grid.appendChild(frag);
    }

    function loadFeed(showFeedback) {
      var url = "feed.json?t=" + Date.now();
      fetch(url, { cache: "no-store" })
        .then(function (resp) {
          if (!resp.ok) throw new Error("HTTP " + resp.status);
          return resp.json();
        })
        .then(function (data) {
          if (!data || !Array.isArray(data.items) || !data.items.length) return;
          cachedItems = data.items;
          section.classList.remove("is-hidden");
          var upd = data._ai_daily && data._ai_daily.updated_at;
          var tpStr = fmtTaipei(upd);
          if (updatedEl && tpStr) {
            updatedEl.textContent = "最新同步：" + tpStr + "（共 " + cachedItems.length + " 則）";
          }
          if (heroUpdatedEl && tpStr) {
            heroUpdatedEl.textContent = "即時更新於 " + tpStr + "（台灣時間）";
          }
          updateTicker(cachedItems);
          renderGrid();
          if (showFeedback) {
            showToast("已同步最新即時快訊（" + (tpStr || "最新") + "）");
          }
        })
        .catch(function () {});
    }

    for (var c = 0; c < catBtns.length; c++) {
      catBtns[c].addEventListener("click", function () {
        currentCat = this.getAttribute("data-live-cat") || "all";
        for (var j = 0; j < catBtns.length; j++) {
          catBtns[j].classList.toggle("is-active", catBtns[j] === this);
        }
        renderGrid();
      });
    }

    if (refreshBtn) {
      refreshBtn.addEventListener("click", function () {
        loadFeed(true);
      });
    }

    loadFeed(false);
    window.setInterval(function () {
      loadFeed(false);
    }, 300000);
  }

  function init() {
    updateRelativeTimes();
    window.setInterval(updateRelativeTimes, 60000);
    initThemeToggle();
    initFuturisticFx();
    initSubscribeModal();
    initPodcastPlayers();
    initHomeLiveWire();
    var reapplyFeed = null;
    var getBookmarks = initCardActions(function () {
      if (reapplyFeed) {
        reapplyFeed();
      }
    });
    reapplyFeed = initFeedPage(getBookmarks);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
