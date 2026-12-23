(function () {
  var mode = "login";
  var $ = function (id) { return document.getElementById(id); };

  function setMode(m) {
    mode = m;
    var signup = m === "signup";
    $("tab-login").setAttribute("aria-selected", String(!signup));
    $("tab-signup").setAttribute("aria-selected", String(signup));
    $("submit").textContent = signup ? "Create account" : "Sign in";
    $("intro").textContent = signup ? "Make an account to start your lists." : "Sign in to see your lists.";
    $("password").setAttribute("autocomplete", signup ? "new-password" : "current-password");
    $("pw-hint").hidden = !signup;
    clearErrors();
  }

  function clearErrors() {
    ["err-login", "err-password", "err-form"].forEach(function (id) { $(id).textContent = ""; });
    $("login").removeAttribute("aria-invalid");
    $("password").removeAttribute("aria-invalid");
  }

  $("tab-login").addEventListener("click", function () { setMode("login"); });
  $("tab-signup").addEventListener("click", function () { setMode("signup"); });

  $("form").addEventListener("submit", function (e) {
    e.preventDefault();
    clearErrors();
    var btn = $("submit");
    btn.disabled = true;
    fetch(mode === "signup" ? "/api/signup" : "/api/login", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Requested-With": "todo" },
      body: JSON.stringify({ login: $("login").value, password: $("password").value })
    }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (b) { return { ok: r.ok, body: b }; });
    }).then(function (res) {
      if (res.ok) { window.location.href = "/"; return; }
      var msg = res.body.error || "Something went wrong. Try again.";
      var target = res.body.field === "login" ? "err-login" : res.body.field === "password" ? "err-password" : "err-form";
      $(target).textContent = msg;
      if (res.body.field) $(res.body.field).setAttribute("aria-invalid", "true");
      btn.disabled = false;
    }).catch(function () {
      $("err-form").textContent = "Could not reach the server. Check your connection.";
      btn.disabled = false;
    });
  });
})();
