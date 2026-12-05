(function () {
  "use strict";

  var CONTENT_ID = "dashboard-content";
  var LOADING_ID = "dashboard-loading";
  var FLASH_ID = "dashboard-flash";
  var NAV_SELECTOR = "a[data-ajax], .nav a, .site-nav a, .cat-links a, .top-link, .mnav-group a, .mnav > summary + .mnav-body a";
  var FORM_SELECTOR = "form[data-ajax], form";
  var IGNORE_CLASSES = "no-ajax, external, btn-green, btn-danger";
  var IGNORE_TARGETS = "_blank, _self, _parent, _top";
  var IGNORE_PROTOCOLS = "mailto:, tel:, javascript:, #";

  var contentEl = null;
  var loadingEl = null;
  var flashEl = null;
  var currentPath = location.pathname + location.search;
  var cache = {};
  var cacheTTL = 5 * 60 * 1000;
  var inFlight = null;

  function init() {
    contentEl = document.getElementById(CONTENT_ID);
    loadingEl = document.getElementById(LOADING_ID);
    flashEl = document.getElementById(FLASH_ID);
    if (!contentEl) return;
    bindLinks();
    bindForms();
    window.addEventListener("popstate", onPopState);
    currentPath = location.pathname + location.search;
  }

  function bindLinks() {
    document.addEventListener("click", function (event) {
      var link = event.target.closest("a");
      if (!link) return;
      var href = link.getAttribute("href");
      if (!href) return;
      if (link.target && IGNORE_TARGETS.indexOf(link.target) !== -1) return;
      if (IGNORE_PROTOCOLS.split(", ").some(function (p) { return href.indexOf(p) === 0; })) return;
      if (link.className && IGNORE_CLASSES.split(",").some(function (c) { return link.classList.contains(c.trim()); })) return;
      if (href.charAt(0) === "#") return;
      if (!isSameOrigin(href)) return;
      var path = normalizePath(href);
      if (path === currentPath) return;
      event.preventDefault();
      navigate(path);
    }, { capture: true, passive: false });
  }

  function bindForms() {
    document.addEventListener("submit", function (event) {
      var form = event.target.closest("form");
      if (!form) return;
      var action = form.getAttribute("action") || location.pathname;
      if (!isSameOrigin(action)) return;
      event.preventDefault();
      submitForm(form, action);
    }, { capture: true, passive: false });
  }

  function isSameOrigin(href) {
    try {
      var url = new URL(href, location.href);
      return url.origin === location.origin;
    } catch (e) {
      return false;
    }
  }

  function normalizePath(href) {
    try {
      var url = new URL(href, location.href);
      return url.pathname + url.search;
    } catch (e) {
      return href;
    }
  }

  function navigate(path, replace) {
    if (inFlight) return;
    currentPath = path;
    if (!replace) {
      history.pushState(null, document.title, path);
    }
    document.title = "Loading\u2026";
    showLoading(true);
    fetchPage(path, function (html, title, flashMessages) {
      if (title) document.title = title;
      if (flashMessages && flashMessages.length) {
        renderFlash(flashMessages);
      }
      contentEl.innerHTML = html;
      showLoading(false);
      bindLinks();
      bindForms();
      initPageScripts();
      window.scrollTo(0, 0);
    }, function () {
      showLoading(false);
      location.href = path;
    });
  }

  function fetchPage(path, onSuccess, onError) {
    var now = Date.now();
    var cached = cache[path];
    if (cached && now - cached.time < cacheTTL) {
      onSuccess(cached.html, cached.title, cached.flash);
      return;
    }
    inFlight = fetch(path, {
      headers: {
        "X-Requested-With": "XMLHttpRequest",
        "Accept": "text/html, application/xhtml+xml",
        "Cache-Control": "no-cache"
      },
      credentials: "same-origin"
    })
    .then(function (response) {
      if (!response.ok) throw new Error("HTTP " + response.status);
      return response.text();
    })
    .then(function (html) {
      var parser = new DOMParser();
      var doc = parser.parseFromString(html, "text/html");
      var titleEl = doc.querySelector("title");
      var title = titleEl ? titleEl.textContent : document.title;
      var newContent = doc.getElementById(CONTENT_ID);
      var fragmentHtml = newContent ? newContent.innerHTML : html;
      cache[path] = { html: fragmentHtml, title: title, flash: [], time: now };
      inFlight = null;
      onSuccess(fragmentHtml, title, []);
    })
    .catch(function (err) {
      inFlight = null;
      onError();
    });
  }

  function submitForm(form, action) {
    var method = (form.getAttribute("method") || "GET").toUpperCase();
    var formData = new FormData(form);
    var btn = form.querySelector("button[type=submit], input[type=submit]");
    if (btn) btn.disabled = true;
    showLoading(true);
    fetch(action, {
      method: method,
      body: method === "GET" ? null : formData,
      headers: {
        "X-Requested-With": "XMLHttpRequest",
        "Accept": "application/json, text/html"
      },
      credentials: "same-origin"
    })
    .then(function (response) {
      if (response.status >= 300 && response.status < 400) {
        var loc = response.headers.get("location");
        if (loc) {
          navigate(normalizePath(loc), false);
          return;
        }
      }
      if (!response.ok) throw new Error("HTTP " + response.status);
      var ct = response.headers.get("content-type") || "";
      if (ct.indexOf("application/json") !== -1) {
        return response.json().then(function (json) {
          showLoading(false);
          if (btn) btn.disabled = false;
          if (json.redirect) {
            navigate(normalizePath(json.redirect), false);
          }
          if (json.flash && json.flash.length) {
            renderFlash(json.flash);
          }
          if (json.message) {
            showToast(json.message);
          }
        });
      }
      return response.text().then(function (html) {
        showLoading(false);
        if (btn) btn.disabled = false;
        contentEl.innerHTML = html;
        bindLinks();
        bindForms();
        initPageScripts();
      });
    })
    .catch(function (err) {
      showLoading(false);
      if (btn) btn.disabled = false;
      showToast("Request failed. Please try again.");
    });
  }

  function onPopState(event) {
    var path = location.pathname + location.search;
    if (path === currentPath) return;
    navigate(path, true);
  }

  function showLoading(show) {
    if (!loadingEl) return;
    loadingEl.style.display = show ? "block" : "none";
    contentEl.style.opacity = show ? "0.5" : "1";
  }

  function renderFlash(messages) {
    if (!flashEl) return;
    flashEl.innerHTML = "";
    messages.forEach(function (item) {
      var div = document.createElement("div");
      div.className = "flash " + (item.kind || "ok");
      div.textContent = item.message;
      flashEl.appendChild(div);
    });
    flashEl.style.display = "block";
    setTimeout(function () {
      flashEl.style.display = "none";
    }, 5000);
  }

  function showToast(message) {
    var toast = document.createElement("div");
    toast.className = "flash ok";
    toast.style.position = "fixed";
    toast.style.top = "72px";
    toast.style.right = "20px";
    toast.style.zIndex = "1000";
    toast.style.background = "hsl(199 89% 48% / 0.10)";
    toast.style.border = "1px solid hsl(199 89% 48% / 0.45)";
    toast.style.color = "#bae6fd";
    toast.style.padding = "12px 16px";
    toast.style.borderRadius = "10px";
    toast.textContent = message;
    document.body.appendChild(toast);
    setTimeout(function () {
      toast.remove();
    }, 4000);
  }

  function initPageScripts() {
    var scripts = contentEl.querySelectorAll("script");
    scripts.forEach(function (oldScript) {
      var newScript = document.createElement("script");
      Array.from(oldScript.attributes).forEach(function (attr) {
        newScript.setAttribute(attr.name, attr.value);
      });
      newScript.textContent = oldScript.textContent;
      oldScript.parentNode.replaceChild(newScript, oldScript);
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();