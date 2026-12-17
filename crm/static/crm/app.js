/* Prospection : petits gestes du quotidien (copier, envoyer, noter un appel au retour). */
(function () {
  "use strict";

  // ---------- Toast ----------
  var toastTimer;
  function toast(msg) {
    var t = document.getElementById("toast");
    if (!t || !msg) return;
    t.textContent = msg;
    t.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { t.classList.remove("show"); }, 2800);
  }
  window.toast = toast;
  document.body.addEventListener("toast", function (e) { toast(e.detail && e.detail.value); });
  document.querySelectorAll(".flash .msg").forEach(function (m) {
    setTimeout(function () { m.style.transition = "opacity .4s"; m.style.opacity = "0"; setTimeout(function () { m.remove(); }, 400); }, 4500);
  });

  // ---------- Copier ----------
  function copy(text) {
    if (navigator.clipboard && window.isSecureContext) {
      return navigator.clipboard.writeText(text).then(function () { toast("Copié"); });
    }
    var ta = document.createElement("textarea");
    ta.value = text; ta.setAttribute("readonly", ""); ta.style.position = "fixed"; ta.style.opacity = "0";
    document.body.appendChild(ta); ta.select();
    try { document.execCommand("copy"); toast("Copié"); } catch (e) { toast("Copie impossible : sélectionne le texte"); }
    ta.remove();
    return Promise.resolve();
  }
  function valueOf(sel) {
    var el = document.querySelector(sel);
    if (!el) return "";
    return "value" in el && el.tagName !== "BUTTON" ? el.value : el.textContent;
  }

  // ---------- Mails et SMS ----------
  function mailParts() {
    return { subject: valueOf("#m-subject"), body: valueOf("#m-body") };
  }

  document.addEventListener("click", function (e) {
    var el = e.target.closest("[data-copy],[data-copy-mail],[data-mailto],[data-gmail],[data-sms],[data-wa],[data-share],[data-close],[data-ask-url],a[href^='tel:'][data-pid]");
    if (!el) return;

    if (el.hasAttribute("data-copy")) { e.preventDefault(); copy(valueOf(el.getAttribute("data-copy"))); return; }
    if (el.hasAttribute("data-copy-mail")) {
      e.preventDefault(); var m = mailParts(); copy("Objet : " + m.subject + "\n\n" + m.body); return;
    }
    if (el.hasAttribute("data-mailto")) {
      e.preventDefault(); var mm = mailParts();
      window.location.href = "mailto:" + el.getAttribute("data-mailto") + "?subject=" + encodeURIComponent(mm.subject) + "&body=" + encodeURIComponent(mm.body);
      return;
    }
    if (el.hasAttribute("data-gmail")) {
      var g = mailParts();
      el.href = "https://mail.google.com/mail/?view=cm&fs=1&to=" + encodeURIComponent(el.getAttribute("data-gmail")) + "&su=" + encodeURIComponent(g.subject) + "&body=" + encodeURIComponent(g.body);
      return; // le lien s'ouvre normalement
    }
    if (el.hasAttribute("data-sms")) {
      el.href = "sms:" + el.getAttribute("data-sms") + "?&body=" + encodeURIComponent(valueOf("#s-body"));
      return;
    }
    if (el.hasAttribute("data-wa")) {
      el.href = "https://wa.me/" + el.getAttribute("data-wa").replace("+", "") + "?text=" + encodeURIComponent(valueOf("#s-body"));
      return;
    }
    if (el.hasAttribute("data-share")) {
      e.preventDefault();
      var url = el.getAttribute("data-share");
      if (navigator.share) { navigator.share({ title: el.getAttribute("data-title") || "", url: url }).catch(function () {}); }
      else { copy(url); }
      return;
    }
    if (el.hasAttribute("data-close")) { e.preventDefault(); closeSheet(true); return; }
    if (el.hasAttribute("data-ask-url")) {
      var site = window.prompt("Adresse de son site (facultatif) :", "");
      if (site === null) { e.preventDefault(); e.stopPropagation(); return; }
      var input = el.form && el.form.querySelector("[name=website]");
      if (input) input.value = site.trim();
      return;
    }
    if (el.matches("a[href^='tel:'][data-pid]")) {
      // On retient l'appel : au retour dans l'appli, on te demande comment ça s'est passé
      try {
        localStorage.setItem("pendingCall", JSON.stringify({ id: el.getAttribute("data-pid"), name: el.getAttribute("data-name") || "", t: Date.now() }));
      } catch (err) { /* navigation privée */ }
    }
  }, true);

  // Compteur de caractères
  document.addEventListener("input", function (e) {
    var c = document.querySelector("[data-count-for='#" + e.target.id + "']");
    if (c) c.textContent = e.target.value.length;
  });

  // Confirmation avant une action sensible
  document.addEventListener("submit", function (e) {
    var msg = e.target.getAttribute("data-confirm");
    if (msg && !window.confirm(msg)) e.preventDefault();
  }, true);

  // ---------- Après un appel : noter le résultat en un geste ----------
  var sheet = document.getElementById("callsheet");
  var current = null;

  function closeSheet(later) {
    if (sheet && sheet.open) sheet.close();
    if (!later) { try { localStorage.removeItem("pendingCall"); } catch (e) {} }
    else { try { localStorage.removeItem("pendingCall"); } catch (e) {} }
  }

  function checkPendingCall() {
    if (!sheet || document.visibilityState !== "visible") return;
    var raw;
    try { raw = localStorage.getItem("pendingCall"); } catch (e) { return; }
    if (!raw) return;
    var c;
    try { c = JSON.parse(raw); } catch (e) { localStorage.removeItem("pendingCall"); return; }
    var age = Date.now() - c.t;
    if (age > 60 * 60 * 1000) { localStorage.removeItem("pendingCall"); return; }
    if (age < 4000) return; // on vient de toucher le bouton, l'appel n'a pas encore eu lieu
    current = c;
    var n = sheet.querySelector("[data-name]");
    if (n) n.textContent = c.name;
    var when = sheet.querySelector("[name=when]");
    if (when && !when.value) {
      var d = new Date(); d.setDate(d.getDate() + 1);
      when.value = d.toISOString().slice(0, 10);
    }
    if (!sheet.open) sheet.showModal();
  }

  if (sheet) {
    document.addEventListener("visibilitychange", checkPendingCall);
    window.addEventListener("pageshow", function () { setTimeout(checkPendingCall, 300); });
    window.addEventListener("focus", function () { setTimeout(checkPendingCall, 300); });
    sheet.addEventListener("click", function (e) { if (e.target === sheet) closeSheet(true); });
    sheet.querySelector("form").addEventListener("submit", function (e) {
      e.preventDefault();
      if (!current) { closeSheet(); return; }
      var fd = new FormData(e.target, e.submitter);
      var token = (document.body.getAttribute("hx-headers") || "").match(/"X-CSRFToken":\s*"([^"]+)"/);
      fetch("/p/" + encodeURIComponent(current.id) + "/resultat/", {
        method: "POST", body: fd, credentials: "same-origin",
        headers: { "X-CSRFToken": token ? token[1] : "", "HX-Request": "true" }
      }).then(function (r) {
        if (!r.ok) throw new Error(r.status);
        var trig = r.headers.get("HX-Trigger");
        var msg = "Noté";
        try { msg = JSON.parse(trig).toast || msg; } catch (err) {}
        toast(msg);
        closeSheet();
        e.target.reset();
        // Si on est sur sa fiche ou sur une liste, on rafraîchit
        if (location.pathname === "/p/" + current.id + "/" || location.pathname === "/" || location.pathname.indexOf("/prospects") === 0 || location.pathname === "/pipeline/") {
          setTimeout(function () { location.reload(); }, 600);
        }
      }).catch(function () { toast("Échec : réessaie depuis la fiche"); });
    });
  }

  // ---------- Application installable ----------
  var sw = document.body.getAttribute("data-sw");
  if (sw && "serviceWorker" in navigator) {
    window.addEventListener("load", function () { navigator.serviceWorker.register(sw, { scope: "/" }).catch(function () {}); });
  }
})();
