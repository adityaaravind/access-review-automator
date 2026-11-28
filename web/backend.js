/* Beta backend wiring for Access Review Automator.
   This file is separate from the original dashboard script on purpose:
   the dashboard keeps working on its own if the backend is down.
   It adds: login, a beta bar (health, Demo/Real, dry-run badge, audit log),
   backend exports, and backend audit-log entries. It never calls a live
   revoke/grant API without the backend's dry-run + confirm checks. */
(function () {
  var bar = document.createElement("div");
  bar.id = "betaBar";
  bar.style.cssText = "position:sticky;top:0;z-index:50;background:#16201b;color:#e8ede9;padding:8px 14px;font:13px system-ui;display:flex;gap:12px;flex-wrap:wrap;align-items:center";
  bar.innerHTML = '<b>BETA — self-hosted</b><span id="betaHealth">Checking backend…</span>' +
    '<span id="betaDry" style="background:#fef3c7;color:#7a4a00;padding:2px 8px;border-radius:999px;font-weight:600">DRY-RUN ONLY</span>' +
    '<button id="betaLogin" style="margin-left:auto;padding:6px 10px;border-radius:8px;border:1px solid #555; background:#fff;cursor:pointer">Log in</button>' +
    '<button id="betaAudit" style="padding:6px 10px;border-radius:8px;border:1px solid #555; background:#fff;cursor:pointer">Audit log</button>' +
    '<button id="betaDemo" style="padding:6px 10px;border-radius:8px;border:1px solid #555; background:#fff;cursor:pointer">Demo data: on</button>';
  document.body.prepend(bar);

  function api(path, opts) {
    return fetch(path, Object.assign({ credentials: "same-origin" }, opts || {}));
  }

  function showLogin() {
    var u = prompt("Username (admin / reviewer):", "admin");
    if (!u) return;
    var p = prompt("Password:");
    if (p === null) return;
    api("/api/auth/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ username: u, password: p }) })
      .then(function (r) { return r.json().then(function (j) { return { ok: r.ok, j: j }; }); })
      .then(function (x) {
        if (x.ok) { alert("Logged in as " + x.j.username + " (" + x.j.role + ")"); refresh(); }
        else alert("Login failed: " + (x.j.detail || "unknown"));
      }).catch(function () { alert("Backend not reachable."); });
  }

  function refresh() {
    api("/api/health").then(function (r) { return r.json(); }).then(function (h) {
      document.getElementById("betaHealth").textContent =
        "Backend: " + h.status + " · live mode: " + (h.live_mode ? "ON — careful" : "off") + " · GitHub: " + (h.github_configured ? "configured" : "not configured");
      document.getElementById("betaDry").textContent = h.live_mode ? "LIVE MODE ON" : "DRY-RUN ONLY";
      document.getElementById("betaDry").style.background = h.live_mode ? "#fdecea" : "#fef3c7";
    }).catch(function () {
      document.getElementById("betaHealth").textContent = "Backend not reachable — showing the static demo only.";
    });
    api("/api/auth/me").then(function (r) {
      if (r.ok) return r.json();
      throw new Error("not logged in");
    }).then(function (me) {
      var b = document.getElementById("betaLogin");
      b.textContent = me.username + " (" + me.role + ") — log out";
    }).catch(function () { /* stay logged out, demo still visible */ });
    api("/api/audit-log?limit=10").then(function (r) { return r.ok ? r.json() : []; }).then(function (rows) {
      var ul = document.getElementById("actionLog");
      if (ul && rows.length) {
        var html = rows.map(function (a) {
          return "<li>[" + (a.dry_run ? "dry-run" : a.result) + "] " + a.action + " — " + (a.target_email || a.system || "") + " by " + a.actor + "</li>";
        }).join("");
        ul.innerHTML = html + ul.innerHTML;
      }
    }).catch(function () {});
    // Empty state: if the backend has no identities, say so plainly.
    api("/api/identities").then(function (r) { return r.ok ? r.json() : null; }).then(function (rows) {
      if (rows && rows.length === 0) {
        var note = document.createElement("p");
        note.style.cssText = "background:#fef3c7;padding:12px;border-radius:12px";
        note.textContent = "No data in the backend yet. Use Demo data, or import a CSV (see README), or sync GitHub read-only.";
        document.querySelector(".wrap").prepend(note);
      }
    }).catch(function () {});
    // Progress counter fix: the in-page counter reads the local `decisions`
    // object, so a Keep/Revoke saved through /api/reviews (e.g. via the API
    // or another session) used to leave it at 0%. Load saved reviews from
    // the backend and merge them in, then re-render. Backend wins on
    // conflict because it is the persisted record; local-only decisions
    // (not yet saved to the backend) are kept.
    api("/api/reviews").then(function (r) { return r.ok ? r.json() : []; }).then(function (rows) {
      if (!rows || !rows.length || typeof window.decisions === "undefined") return;
      var changed = false;
      rows.forEach(function (rev) {
        if (rev && rev.identity_email && (rev.decision === "Keep" || rev.decision === "Revoke") &&
            window.decisions[rev.identity_email] !== rev.decision) {
          window.decisions[rev.identity_email] = rev.decision;
          changed = true;
        }
      });
      if (changed && typeof window.render === "function") window.render();
    }).catch(function () {});
  }

  document.getElementById("betaLogin").addEventListener("click", function () {
    api("/api/auth/me").then(function (r) {
      if (r.ok) {
        api("/api/auth/logout", { method: "POST" }).then(function () { location.reload(); });
      } else showLogin();
    });
  });
  document.getElementById("betaAudit").addEventListener("click", function () {
    api("/api/audit-log?limit=50").then(function (r) { return r.json(); }).then(function (rows) {
      alert(rows.map(function (a) { return (a.created_at || "") + "  " + a.actor + "  " + a.action + "  " + (a.target_email || "") + "  " + a.system + "  [" + a.result + "]"; }).join("\n") || "No audit entries yet.");
    }).catch(function () { alert("Audit log needs a login first."); });
  });
  document.getElementById("betaDemo").addEventListener("click", function () {
    if (!confirm("Clear demo data? This removes the 28 fictional identities from the backend. You can re-seed them from /api/demo/seed.")) return;
    api("/api/demo/clear", { method: "POST" }).then(function (r) { return r.json(); }).then(function (j) { alert(JSON.stringify(j)); location.reload(); })
      .catch(function () { alert("Demo clear needs an admin login first."); });
  });

  // Point the export buttons at the backend when it is up, keep the
  // original client-side export as a fallback if it is down.
  function wireExport(id, url) {
    var btn = document.getElementById(id);
    if (!btn) return;
    btn.addEventListener("click", function (e) {
      api(url).then(function (r) {
        if (!r.ok) throw new Error("backend export needs login");
        return r.blob();
      }).then(function (blob) {
        e.preventDefault(); e.stopPropagation();
        var a = document.createElement("a");
        a.href = URL.createObjectURL(blob);
        a.download = url.indexOf("csv") > -1 ? "access-review-register.csv" : "evidence-pack.json";
        a.click();
      }).catch(function () { /* fall through to the original handler */ });
    }, true);
  }
  wireExport("csvBtn", "/api/export/csv");
  wireExport("packBtn", "/api/export/json");
  wireExport("csvBtn2", "/api/export/csv");
  wireExport("packBtn2", "/api/export/json");

  refresh();
})();
