(function () {
  "use strict";

  var CONTENT_ID = "dashboard-content";
  var FLASH_ID = "dashboard-flash";
  var IGNORE_CLASSES = "no-ajax, external, btn-green, btn-danger";
  var IGNORE_TARGETS = "_blank, _self, _parent, _top";
  var IGNORE_PROTOCOLS = "mailto:, tel:, javascript:, #";

  var contentEl = null;
  var flashEl = null;
  var currentPath = location.pathname + location.search;
  var cache = {};
  var inFlight = null;
  var listenersBound = false;
  var CACHE_TTL = 300000; // 5 minutes — serve cached pages instantly

  function init() {
    contentEl = document.getElementById(CONTENT_ID);
    flashEl = document.getElementById(FLASH_ID);
    if (!contentEl) return;
    if (!listenersBound) {
      bindLinks();
      bindForms();
      window.addEventListener("popstate", onPopState);
      listenersBound = true;
    }
    currentPath = location.pathname + location.search;
    // Cache the currently rendered page so back-navigation is instant.
    var now = Date.now();
    cache[currentPath] = {
      html: contentEl.innerHTML,
      title: document.title,
      flash: [],
      time: now
    };
    // Pre-fetch every sidebar nav link in the background so the first
    // click on any page is instant (no network request, no DOM parse).
    setTimeout(prefetchAll, 0);
  }

  function prefetchPage(path) {
    var now = Date.now();
    var cached = cache[path];
    if (cached && now - cached.time < CACHE_TTL) return;
    fetch(path, {
      headers: {
        "X-Requested-With": "XMLHttpRequest",
        "Accept": "text/html, application/xhtml+xml",
        "Cache-Control": "no-cache"
      },
      credentials: "same-origin"
    })
    .then(function (response) {
      if (!response.ok) return;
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
    })
    .catch(function () {
      // Silently ignore pre-fetch failures — navigation still works.
    });
  }

  function prefetchAll() {
    var links = document.querySelectorAll("a[href]");
    for (var i = 0; i < links.length; i++) {
      var link = links[i];
      var href = link.getAttribute("href");
      if (!href) continue;
      if (IGNORE_PROTOCOLS.split(", ").some(function (p) { return href.indexOf(p) === 0; })) continue;
      if (href.charAt(0) === "#") continue;
      if (!isSameOrigin(href)) continue;
      var path = normalizePath(href);
      if (path === currentPath) continue;
      prefetchPage(path);
    }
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
      // "Manage" buttons on server cards: full page reload so the guild sidebar re-renders.
      if (link.classList.contains("server-go")) {
        location.href = href;
        return;
      }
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

  function clearCache(path) {
    delete cache[path];
  }

  function navigate(path, replace) {
    if (inFlight) return;
    currentPath = path;
    if (!replace) {
      history.pushState(null, document.title, path);
    }
    var cached = cache[path];
    var now = Date.now();
    if (cached && now - cached.time < CACHE_TTL) {
      if (cached.title) document.title = cached.title;
      if (cached.flash && cached.flash.length) {
        renderFlash(cached.flash);
      }
      contentEl.innerHTML = cached.html;
      bindLinks();
      bindForms();
      initPageScripts();
      window.scrollTo(0, 0);
      return;
    }
    fetchPage(path, function (html, title, flashMessages) {
      if (title) document.title = title;
      if (flashMessages && flashMessages.length) {
        renderFlash(flashMessages);
      }
      contentEl.innerHTML = html;
      bindLinks();
      bindForms();
      initPageScripts();
      window.scrollTo(0, 0);
    }, function () {
      location.href = path;
    });
  }

  function fetchPage(path, onSuccess, onError) {
    var now = Date.now();
    var cached = cache[path];
    if (cached && now - cached.time < CACHE_TTL) {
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

  function appendQueryParams(url, formData) {
    var params = new URLSearchParams();
    for (var pair of formData.entries()) {
      params.append(pair[0], pair[1]);
    }
    var separator = url.indexOf("?") === -1 ? "?" : "&";
    return url + separator + params.toString();
  }

  function submitForm(form, action) {
    var method = (form.getAttribute("method") || "GET").toUpperCase();
    var formData = new FormData(form);
    var btn = form.querySelector("button[type=submit], input[type=submit]");
    if (btn) btn.disabled = true;

    if (method === "GET") {
      action = appendQueryParams(action, formData);
    }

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
          clearCache(normalizePath(loc));
          navigate(normalizePath(loc), false);
          return;
        }
      }
      if (!response.ok) throw new Error("HTTP " + response.status);
      var ct = response.headers.get("content-type") || "";
      if (ct.indexOf("application/json") !== -1) {
        return response.json().then(function (json) {
          if (btn) btn.disabled = false;
          if (json.redirect) {
            clearCache(normalizePath(json.redirect));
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
        if (btn) btn.disabled = false;
        contentEl.innerHTML = html;
        bindLinks();
        bindForms();
        initPageScripts();
      });
    })
    .catch(function (err) {
      if (btn) btn.disabled = false;
      var msg = err && err.message ? err.message : "Request failed.";
      showToast(msg + ". Please try again.");
    });
  }

  function onPopState(event) {
    var path = location.pathname + location.search;
    if (path === currentPath) return;
    navigate(path, true);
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
    toast.className = "flash error";
    toast.style.position = "fixed";
    toast.style.top = "76px";
    toast.style.right = "20px";
    toast.style.zIndex = "1000";
    toast.style.background = "hsl(356 89% 48% / 0.10)";
    toast.style.border = "1px solid hsl(356 89% 48% / 0.45)";
    toast.style.color = "#fca5a5";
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
