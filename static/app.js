(function () {
  var $ = function (id) { return document.getElementById(id); };
  var state = { lists: [], current: null, items: [], filter: "all" };

  function el(tag, props, children) {
    var n = document.createElement(tag);
    Object.keys(props || {}).forEach(function (k) {
      if (k === "text") n.textContent = props[k];
      else if (k === "class") n.className = props[k];
      else if (k.slice(0, 2) === "on") n.addEventListener(k.slice(2), props[k]);
      else n.setAttribute(k, props[k]);
    });
    (children || []).forEach(function (c) { if (c) n.appendChild(c); });
    return n;
  }

  function api(method, url, body) {
    var opts = { method: method, headers: { "X-Requested-With": "todo" } };
    if (body !== undefined) {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(body);
    }
    return fetch(url, opts).then(function (r) {
      if (r.status === 401) { window.location.href = "/login"; return Promise.reject(new Error("auth")); }
      return r.json().catch(function () { return {}; }).then(function (b) {
        if (!r.ok) { var e = new Error(b.error || "Something went wrong."); e.message = b.error || e.message; throw e; }
        return b;
      });
    });
  }

  function confirmBox(text, okLabel) {
    return new Promise(function (resolve) {
      var d = $("confirm");
      $("confirm-text").textContent = text;
      $("confirm-ok").textContent = okLabel || "Delete";
      d.addEventListener("close", function h() {
        d.removeEventListener("close", h);
        resolve(d.returnValue === "ok");
      });
      d.showModal();
    });
  }

  function say(id, msg) { $(id).textContent = msg || ""; }

  // ---------- lists ----------
  function loadLists(selectId) {
    return api("GET", "/api/lists").then(function (b) {
      state.lists = b.lists;
      if (selectId !== undefined) state.current = selectId;
      if (!state.lists.some(function (l) { return l.id === state.current; })) {
        state.current = state.lists.length ? state.lists[0].id : null;
      }
      renderLists();
      return state.current ? loadItems() : renderMain();
    });
  }

  function renderLists() {
    var ul = $("lists");
    ul.textContent = "";
    $("no-lists").hidden = state.lists.length > 0;
    state.lists.forEach(function (l) {
      var active = l.id === state.current;
      var btn = el("button", {
        type: "button", class: "list-btn" + (active ? " active" : ""),
        "aria-current": active ? "true" : "false",
        onclick: function () { state.current = l.id; state.filter = "all"; renderLists(); loadItems(); }
      }, [el("span", { class: "list-name", text: l.name }),
          el("span", { class: "badge", text: String(l.open), "aria-label": l.open + " open" })]);
      ul.appendChild(el("li", {}, [btn]));
    });
  }

  $("new-list").addEventListener("submit", function (e) {
    e.preventDefault();
    var input = $("new-list-name");
    say("err-list", "");
    api("POST", "/api/lists", { name: input.value }).then(function (l) {
      input.value = "";
      return loadLists(l.id);
    }).catch(function (er) { say("err-list", er.message); });
  });

  // ---------- items ----------
  function loadItems() {
    return api("GET", "/api/lists/" + state.current + "/items").then(function (b) {
      state.items = b.items;
      syncCount(b.list);
      renderMain();
    });
  }

  function syncCount(list) {
    state.lists = state.lists.map(function (l) { return l.id === list.id ? list : l; });
    renderLists();
  }

  function currentList() {
    return state.lists.filter(function (l) { return l.id === state.current; })[0];
  }

  function renderMain() {
    var main = $("main");
    main.textContent = "";
    var list = currentList();
    if (!list) {
      main.appendChild(el("p", { class: "muted empty", text: "Pick a list, or create one to get started." }));
      return;
    }

    // title + rename + delete
    var head = el("div", { class: "head" });
    var title = el("h2", { text: list.name });
    var renameBtn = el("button", { type: "button", "aria-label": "Rename list " + list.name, text: "Rename" });
    var delBtn = el("button", { type: "button", class: "danger-outline", "aria-label": "Delete list " + list.name, text: "Delete list" });
    renameBtn.addEventListener("click", function () { startRename(head, list); });
    delBtn.addEventListener("click", function () {
      confirmBox('Delete the list "' + list.name + '" and all its items? This cannot be undone.', "Delete list").then(function (ok) {
        if (ok) api("DELETE", "/api/lists/" + list.id).then(function () { return loadLists(null); })
          .catch(function (er) { say("err-main", er.message); });
      });
    });
    head.appendChild(title);
    head.appendChild(el("span", { class: "grow" }));
    head.appendChild(renameBtn);
    head.appendChild(delBtn);
    main.appendChild(head);

    main.appendChild(el("p", { class: "muted", id: "count",
      text: list.open + (list.open === 1 ? " item open" : " items open") + " of " + list.total }));

    // add item
    var form = el("form", { class: "row", novalidate: "" });
    var input = el("input", { id: "new-item", placeholder: "Add an item", maxlength: "300", autocomplete: "off" });
    form.appendChild(el("label", { for: "new-item", class: "sr", text: "New item" }));
    form.appendChild(input);
    form.appendChild(el("button", { class: "primary", type: "submit", text: "Add" }));
    form.addEventListener("submit", function (e) {
      e.preventDefault();
      say("err-main", "");
      api("POST", "/api/lists/" + list.id + "/items", { text: input.value }).then(function (b) {
        state.items.push(b.item);
        syncCount(b.list);
        renderMain();
        $("new-item").focus();
      }).catch(function (er) { say("err-main", er.message); });
    });
    main.appendChild(form);
    main.appendChild(el("p", { class: "field-error", id: "err-main", role: "alert" }));

    // filters
    var tools = el("div", { class: "row filters", role: "group", "aria-label": "Filter items" });
    [["all", "All"], ["open", "Open"], ["done", "Done"]].forEach(function (f) {
      tools.appendChild(el("button", {
        type: "button", class: "chip", "aria-pressed": String(state.filter === f[0]), text: f[1],
        onclick: function () { state.filter = f[0]; renderMain(); }
      }));
    });
    tools.appendChild(el("span", { class: "grow" }));
    if (state.items.some(function (i) { return i.done; })) {
      tools.appendChild(el("button", { type: "button", text: "Clear completed", onclick: function () {
        confirmBox("Remove all completed items from this list?", "Clear completed").then(function (ok) {
          if (ok) api("DELETE", "/api/lists/" + list.id + "/completed").then(function (b) {
            state.items = state.items.filter(function (i) { return !i.done; });
            syncCount(b.list); renderMain();
          });
        });
      } }));
    }
    main.appendChild(tools);

    // items: open first, done at the bottom
    var shown = state.items.filter(function (i) {
      return state.filter === "all" || (state.filter === "open" ? !i.done : i.done);
    });
    shown.sort(function (a, b) { return (a.done - b.done) || (a.id - b.id); });
    if (!shown.length) {
      main.appendChild(el("p", { class: "muted empty",
        text: state.items.length ? "Nothing in this view." : "No items yet. Add your first one above." }));
    }
    var ul = el("ul", { class: "items" });
    shown.forEach(function (it) { ul.appendChild(itemRow(it, list)); });
    main.appendChild(ul);
  }

  function startRename(head, list) {
    head.textContent = "";
    var input = el("input", { value: list.name, maxlength: "100", "aria-label": "List name" });
    var save = el("button", { class: "primary", type: "submit", text: "Save" });
    var cancel = el("button", { type: "button", text: "Cancel", onclick: renderMain });
    var form = el("form", { class: "row grow", novalidate: "" }, [input, save, cancel]);
    form.addEventListener("submit", function (e) {
      e.preventDefault();
      api("PATCH", "/api/lists/" + list.id, { name: input.value }).then(function (l) {
        syncCount(l); renderMain();
      }).catch(function (er) { say("err-main", er.message); });
    });
    head.appendChild(form);
    input.focus(); input.select();
  }

  function itemRow(it, list) {
    var li = el("li", { class: "item" + (it.done ? " done" : "") });
    var box = el("input", { type: "checkbox", "aria-label": (it.done ? "Mark not done: " : "Mark done: ") + it.text });
    box.checked = it.done;
    box.addEventListener("change", function () {
      api("PATCH", "/api/items/" + it.id, { done: box.checked }).then(function (b) {
        it.done = b.item.done; syncCount(b.list); renderMain();
      }).catch(function (er) { box.checked = it.done; say("err-main", er.message); });
    });
    var label = el("span", { class: "text", text: it.text });
    var edit = el("button", { type: "button", "aria-label": "Edit " + it.text, text: "Edit" });
    var del = el("button", { type: "button", class: "danger-outline", "aria-label": "Delete " + it.text, text: "Delete" });
    edit.addEventListener("click", function () {
      var input = el("input", { value: it.text, maxlength: "300", "aria-label": "Item text" });
      var save = el("button", { class: "primary", type: "submit", text: "Save" });
      var cancel = el("button", { type: "button", text: "Cancel", onclick: renderMain });
      var form = el("form", { class: "row grow", novalidate: "" }, [input, save, cancel]);
      form.addEventListener("submit", function (e) {
        e.preventDefault();
        api("PATCH", "/api/items/" + it.id, { text: input.value }).then(function (b) {
          it.text = b.item.text; renderMain();
        }).catch(function (er) { say("err-main", er.message); });
      });
      li.textContent = ""; li.appendChild(form); input.focus(); input.select();
    });
    del.addEventListener("click", function () {
      api("DELETE", "/api/items/" + it.id).then(function (b) {
        state.items = state.items.filter(function (x) { return x.id !== it.id; });
        syncCount(b.list); renderMain();
      }).catch(function (er) { say("err-main", er.message); });
    });
    li.appendChild(box); li.appendChild(label); li.appendChild(edit); li.appendChild(del);
    return li;
  }

  // ---------- start ----------
  $("logout").addEventListener("click", function () {
    api("POST", "/api/logout", {}).then(function () { window.location.href = "/login"; });
  });
  api("GET", "/api/me").then(function (b) {
    if (!b.user) { window.location.href = "/login"; return; }
    $("who").textContent = b.user;
    return loadLists();
  });
})();
