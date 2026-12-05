(function () {
  "use strict";

  var CONTENT_ID = "dashboard-content";
  var FLASH_ID = "dashboard-flash";
  var IGNORE_CLASSES = "no-ajax, external, btn-green, btn-danger";
  var IGNORE_TARGETS = "_blank, _self, _parent, _top";
  var IGNORE_PROTOCOLS = "mailto:, tel:, javascript:, #";

  var contentEl = null;
  var flashEl = null;
  var currentToast = null;
  var currentPath = location.pathname + location.search;
  var cache = {};
  var inFlight = null;
  var formSubmitting = false;
  var listenersBound = false;
  var selfRolesBound = false;
  var formsBound = false;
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
    initSelfRoles();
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
    if (formsBound) return;
    formsBound = true;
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
    exitContent(function () {
      var cached = cache[path];
      var now = Date.now();
      if (cached && now - cached.time < CACHE_TTL) {
        if (cached.title) document.title = cached.title;
        if (cached.flash && cached.flash.length) {
          renderFlash(cached.flash);
        }
        contentEl.innerHTML = cached.html;
        bindLinks();
        initPageScripts();
        initSelfRoles();
        enterContent();
        window.scrollTo(0, 0);
        highlightNav(path);
        return;
      }
      fetchPage(path, function (html, title, flashMessages) {
        if (title) document.title = title;
        if (flashMessages && flashMessages.length) {
          renderFlash(flashMessages);
        }
        contentEl.innerHTML = html;
        bindLinks();
        initPageScripts();
        initSelfRoles();
        enterContent();
        window.scrollTo(0, 0);
        highlightNav(path);
      }, function () {
        enterContent();
        location.href = path;
      });
    });
  }

  function exitContent(done) {
    contentEl.style.opacity = "0";
    setTimeout(done, 170);
  }

  function enterContent() {
    contentEl.style.opacity = "1";
  }

  function highlightNav(path) {
    document.querySelectorAll(".nav-highlight").forEach(function (el) {
      el.classList.remove("nav-highlight");
    });
    var links = document.querySelectorAll(".site-nav > li > a, .mnav-body .site-nav > li > a");
    var target = null;
    for (var i = 0; i < links.length; i++) {
      var href = links[i].getAttribute("href");
      if (!href) continue;
      if (normalizePath(href) === path) { target = links[i]; break; }
    }
    if (target) {
      var li = target.closest("li");
      if (li) {
        li.classList.add("nav-highlight");
        try { li.scrollIntoView({ behavior: "smooth", block: "nearest", inline: "nearest" }); } catch (e) {}
        setTimeout(function () { li.classList.remove("nav-highlight"); }, 700);
      }
    }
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
    if (formSubmitting) return;
    if (form.dataset.submitting === "1") return;
    form.dataset.submitting = "1";
    formSubmitting = true;
    var method = (form.getAttribute("method") || "GET").toUpperCase();

    // Sync the editable Discord preview back into the textarea so it submits.
    var preview = document.getElementById("panel-preview");
    var textarea = document.getElementById("panel-message");
    if (preview && textarea && textarea.style.display === "none") {
      textarea.value = preview.innerText || "";
    }

    var formData = new FormData(form);
    var btn = form.querySelector("button[type=submit], input[type=submit]");
    if (btn) btn.disabled = true;

    if (method === "GET") {
      action = appendQueryParams(action, formData);
    }

    function release() {
      formSubmitting = false;
      form.dataset.submitting = "0";
      if (btn) btn.disabled = false;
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
          release();
          clearCache(normalizePath(loc));
          navigate(normalizePath(loc), false);
          return;
        }
      }
      if (!response.ok) throw new Error("HTTP " + response.status);
      var ct = response.headers.get("content-type") || "";
      if (ct.indexOf("application/json") !== -1) {
        return response.json().then(function (json) {
          release();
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
        release();
        contentEl.innerHTML = html;
        bindLinks();
        initPageScripts();
      });
    })
    .catch(function (err) {
      release();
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
    if (currentToast) {
      currentToast.remove();
      currentToast = null;
    }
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
    currentToast = toast;
    document.body.appendChild(toast);
    setTimeout(function () {
      if (currentToast === toast) {
        toast.remove();
        currentToast = null;
      }
    }, 4000);
  }

  function initSelfRoles() {
    if (currentPath.indexOf("/selfroles") === -1) return;
    var meta = document.querySelector('meta[name="csrf-token"]');
    var defaultCsrf = meta ? meta.getAttribute("content") : "";

    if (!selfRolesBound) {
      selfRolesBound = true;
      document.addEventListener("click", function (event) {
        var btn = event.target.closest(".selfrole-remove");
        if (btn) {
          event.preventDefault();
          handleSelfRoleRemove(btn, defaultCsrf);
        }
        var allBtn = event.target.closest(".selfrole-remove-all");
        if (allBtn) {
          event.preventDefault();
          if (confirm("Remove all self-roles from the panel? This cannot be undone.")) {
            handleSelfRoleRemoveAll(allBtn, defaultCsrf);
          }
        }
        var toolbarButton = event.target.closest(".rt-toolbar [data-format]");
        if (toolbarButton) {
          event.preventDefault();
          var format = toolbarButton.getAttribute("data-format");
          if (format === "preview") {
            togglePreview();
            return;
          }
          ensureEditMode();
          var textarea = document.getElementById("panel-message");
          if (textarea) {
            applyFormat(textarea, format);
            textarea.focus();
          }
        }
        if (event.target.closest("#include-message")) {
          syncEditorVisibility();
        }
        var clearBtn = event.target.closest(".clear-field");
        if (clearBtn) {
          event.preventDefault();
          var targetId = clearBtn.getAttribute("data-target");
          var defaultVal = clearBtn.getAttribute("data-default");
          var input = document.getElementById(targetId);
          if (input && confirm("Clear panel " + targetId + "? This will remove it from your post.")) {
            input.value = "";
            input.focus();
          }
        }
      }, { passive: false });

    document.addEventListener("change", function (event) {
      var picker = event.target.closest(".style-select");
      if (!picker) return;
      var roleId = picker.getAttribute("data-role-id");
      var meta = document.querySelector('meta[name="csrf-token"]');
      var csrf = meta ? meta.getAttribute("content") : "";
      var formData = new FormData();
      formData.append("action", "update_style");
      formData.append("role_id", roleId);
      formData.append("style", picker.value);
      formData.append("csrf_token", csrf);
      fetch(location.pathname + location.search, {
        method: "POST",
        body: formData,
        headers: {
          "X-Requested-With": "XMLHttpRequest",
          "Accept": "application/json"
        },
        credentials: "same-origin"
      })
      .then(function (response) {
        if (!response.ok) throw new Error("HTTP " + response.status);
        return response.json();
      })
      .then(function (json) {
        if (json && json.message) showToast(json.message);
        clearCache(normalizePath(location.pathname + location.search));
      })
      .catch(function (err) {
        var msg = err && err.message ? err.message : "Request failed.";
        showToast(msg + ". Please try again.");
      });
    }, { passive: false });

    // Font style select: wrap selected text with the chosen Discord markdown style
    var fontSelect = document.querySelector(".rt-toolbar .rt-font");
    if (fontSelect) {
      fontSelect.addEventListener("change", function () {
        ensureEditMode();
        var style = fontSelect.value;
        var textarea = document.getElementById("panel-message");
        if (!textarea) return;
        var start = textarea.selectionStart, end = textarea.selectionEnd;
        var text = textarea.value;
        var selected = text.slice(start, end);
        if (!selected) {
          selected = {
            normal: "normal text",
            bold: "bold text",
            italic: "italic text",
            "bold-italic": "bold italic text",
            underline: "underlined text",
            strike: "strikethrough text",
            code: "code text",
            spoiler: "spoiler text",
            quote: "quoted text"
          }[style] || "text";
        }
        var wrap = {
          normal: selected,
          bold: "**" + selected + "**",
          italic: "*" + selected + "*",
          "bold-italic": "***" + selected + "***",
          underline: "__" + selected + "__",
          strike: "~~" + selected + "~~",
          code: "`" + selected + "`",
          spoiler: "||" + selected + "||",
          quote: "> " + selected
        }[style] || selected;
        textarea.value = text.slice(0, start) + wrap + text.slice(end);
        textarea.selectionStart = textarea.selectionEnd = start + wrap.length;
        fontSelect.value = "normal";
        textarea.focus();
      });
    }

    // Auto-submit panel selection mode when a mode button is clicked (AJAX, no page reload)
    document.addEventListener("click", function (event) {
      var btn = event.target.closest(".mode-btn");
      if (!btn) return;
      event.preventDefault();
      var mode = btn.getAttribute("data-mode");
      var hidden = document.getElementById("mode-exclusive");
      if (!hidden) return;
      hidden.value = mode;
      document.querySelectorAll(".mode-btn").forEach(function (b) {
        b.classList.remove("mode-selected");
      });
      btn.classList.add("mode-selected");
      clearCache(normalizePath(location.pathname + location.search));
      var meta = document.querySelector('meta[name="csrf-token"]');
      var csrf = meta ? meta.getAttribute("content") : "";
      var formData = new FormData();
      formData.append("action", "update_exclusive");
      formData.append("exclusive", mode);
      formData.append("csrf_token", csrf);
      fetch(location.pathname + location.search, {
        method: "POST",
        body: formData,
        headers: {
          "X-Requested-With": "XMLHttpRequest",
          "Accept": "application/json"
        },
        credentials: "same-origin"
      })
      .then(function (response) {
        if (!response.ok) throw new Error("HTTP " + response.status);
        return response.json();
      })
      .then(function (json) {
        if (json && json.message) showToast(json.message);
      })
      .catch(function (err) {
        var msg = err && err.message ? err.message : "Request failed.";
        showToast(msg + ". Please try again.");
      });
    }, { passive: false });

    syncEditorVisibility();
    }
  }

  function syncEditorVisibility() {
    var checkbox = document.getElementById("include-message");
    var editor = document.getElementById("message-editor");
    if (checkbox && editor) {
      var showing = checkbox.checked;
      editor.style.display = showing ? "" : "none";
      if (showing) {
        setTimeout(function () {
          editor.scrollIntoView({ behavior: "smooth", block: "start" });
          window.scrollBy(0, -16);
        }, 40);
      }
    }
  }

  function handleSelfRoleRemove(btn, defaultCsrf) {
    var roleId = btn.getAttribute("data-role-id");
    var csrf = btn.getAttribute("data-csrf") || defaultCsrf;
    var row = btn.closest("tr[data-role-id]");
    if (row) {
      row.style.transition = "opacity 160ms ease, transform 160ms ease";
      row.style.opacity = "0";
      row.style.transform = "translateX(8px)";
    }
    var formData = new FormData();
    formData.append("action", "remove");
    formData.append("role_id", roleId);
    formData.append("csrf_token", csrf);
    fetch(location.pathname + location.search, {
      method: "POST",
      body: formData,
      headers: {
        "X-Requested-With": "XMLHttpRequest",
        "Accept": "application/json"
      },
      credentials: "same-origin"
    })
    .then(function (response) {
      if (!response.ok) throw new Error("HTTP " + response.status);
      return response.json();
    })
    .then(function (json) {
      if (row) row.remove();
      if (json && json.message) showToast(json.message);
      clearCache(normalizePath(location.pathname + location.search));
    })
    .catch(function (err) {
      if (row) {
        row.style.opacity = "";
        row.style.transform = "";
      }
      var msg = err && err.message ? err.message : "Request failed.";
      showToast(msg + ". Please try again.");
    });
  }

  function handleSelfRoleRemoveAll(btn, defaultCsrf) {
    var csrf = btn.getAttribute("data-csrf") || defaultCsrf;
    var rows = document.querySelectorAll("tr[data-role-id]");
    rows.forEach(function (row) {
      row.style.transition = "opacity 160ms ease, transform 160ms ease";
      row.style.opacity = "0";
      row.style.transform = "translateX(8px)";
    });
    var formData = new FormData();
    formData.append("action", "remove_all");
    formData.append("csrf_token", csrf);
    fetch(location.pathname + location.search, {
      method: "POST",
      body: formData,
      headers: {
        "X-Requested-With": "XMLHttpRequest",
        "Accept": "application/json"
      },
      credentials: "same-origin"
    })
    .then(function (response) {
      if (!response.ok) throw new Error("HTTP " + response.status);
      return response.json();
    })
    .then(function (json) {
      rows.forEach(function (row) { row.remove(); });
      var emptyMsg = document.querySelector(".uk-card.card .muted");
      if (!emptyMsg) {
        var panelCard = document.querySelector(".uk-card.card");
        // find the card containing the On the panel heading
        document.querySelectorAll(".uk-card.card").forEach(function (card) {
          if (card.querySelector("h2") && card.querySelector("h2").textContent.indexOf("On the panel") !== -1) {
            panelCard = card;
          }
        });
        var p = document.createElement("p");
        p.className = "muted";
        p.textContent = "No self-roles yet.";
        var table = panelCard.querySelector("table");
        if (table) table.replaceWith(p);
      }
      if (json && json.message) showToast(json.message);
      clearCache(normalizePath(location.pathname + location.search));
    })
    .catch(function (err) {
      rows.forEach(function (row) {
        row.style.opacity = "";
        row.style.transform = "";
      });
      var msg = err && err.message ? err.message : "Request failed.";
      showToast(msg + ". Please try again.");
    });
  }

  function applyFormat(textarea, format) {
    var start = textarea.selectionStart, end = textarea.selectionEnd;
    var text = textarea.value;
    var selected = text.slice(start, end);
    var insert = "";
    switch (format) {
      case "bold": insert = "**" + (selected || "bold text") + "**"; break;
      case "italic": insert = "*" + (selected || "italic text") + "*"; break;
      case "underline": insert = "__" + (selected || "underlined") + "__"; break;
      case "strike": insert = "~~" + (selected || "strikethrough") + "~~"; break;
      case "code": insert = "`" + (selected || "code") + "`"; break;
      case "quote":
        if (selected) {
          insert = selected.split("\n").map(function (line) { return "> " + line; }).join("\n") + "\n";
        } else { insert = "> quoted text\n"; }
        break;
      case "heading": insert = (selected ? "# " + selected : "# Heading") + "\n"; break;
      case "unordered-list":
        if (selected) {
          insert = selected.split("\n").map(function (line) { return "- " + line; }).join("\n") + "\n";
        } else { insert = "- item\n"; }
        break;
      case "ordered-list":
        if (selected) {
          insert = selected.split("\n").map(function (line, i) { return (i + 1) + ". " + line; }).join("\n") + "\n";
        } else { insert = "1. item\n"; }
        break;
      case "link":
        var url = prompt("Paste the link URL:");
        if (url === null) return;
        insert = "[" + (selected || "link text") + "](" + url + ")";
        break;
      case "clear": insert = selected; break;
      case "preview":
        togglePreview();
        return;
      default: insert = selected;
    }
    textarea.value = text.slice(0, start) + insert + text.slice(end);
    textarea.selectionStart = textarea.selectionEnd = start + insert.length;
  }

  function ensureEditMode() {
    var textarea = document.getElementById("panel-message");
    var preview = document.getElementById("panel-preview");
    if (!textarea || !preview) return;
    if (textarea.style.display === "none") {
      textarea.value = preview.innerText || "";
      textarea.style.display = "";
      preview.style.display = "none";
    }
  }

  function enterPreview() {
    var textarea = document.getElementById("panel-message");
    var preview = document.getElementById("panel-preview");
    if (!textarea || !preview) return;
    preview.innerHTML = discordMarkdownToHtml(textarea.value);
    textarea.style.display = "none";
    preview.style.display = "";
    preview.focus();
  }

  function togglePreview() {
    var textarea = document.getElementById("panel-message");
    var preview = document.getElementById("panel-preview");
    if (!textarea || !preview) return;
    var inPreview = textarea.style.display === "none";
    if (inPreview) {
      textarea.value = preview.innerText || "";
      textarea.style.display = "";
      preview.style.display = "none";
    } else {
      enterPreview();
    }
  }

  function discordMarkdownToHtml(text) {
    if (!text) return "<em>Empty message</em>";
    var html = text
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      // links [text](url)
      .replace(/\[([^\]]+)\]\(([^)]+)\)/g, '<a href="$2" target="_blank" rel="noopener" style="color:#00a2ff;text-decoration:none;">$1</a>')
      // spoilers ||text||
      .replace(/\|\|([^|]+?)\|\|/g, '<span class="spoiler">$1</span>')
      // bold **text** (must be before italic)
      .replace(/\*\*\n?([^*]+?)\n?\*\*/g, '<strong>$1</strong>')
      // italic *text* (not part of **)
      .replace(/(?<!\*)\*(?!\*)\n?([^*]+?)\n?(?<!\*)\*(?!\*)/g, '<em>$1</em>')
      // underline __text__
      .replace(/__\n?([^_]+?)\n?__/g, '<u>$1</u>')
      // strikethrough ~~text~~
      .replace(/~~\n?([^~]+?)\n?~~/g, '<del>$1</del>')
      // inline code `text`
      .replace(/`([^`]+?)`/g, '<code>$1</code>')
      // blockquotes > text
      .replace(/^>(.*)$/gm, '<blockquote>$1</blockquote>')
      // line breaks
      .replace(/\n/g, "<br>");
    return html;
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
