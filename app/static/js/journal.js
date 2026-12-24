/* Gandurile si lucrurile invatate, editate direct in pagina.
   Totul merge prin fetch: daca salvarea esueaza (retea, sesiune expirata),
   textul ramane in casuta si nu se pierde. */
"use strict";

(function () {
  async function post(url, payload) {
    const r = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json", "Accept": "application/json" },
      body: JSON.stringify(payload),
    });
    // sesiune expirata: serverul redirecteaza la login si raspunde cu HTML
    if (r.redirected) throw new Error("sesiunea a expirat — copiază textul și intră din nou în cont");
    const data = await r.json().catch(() => null);
    if (!r.ok || !data) throw new Error((data && data.error) || "HTTP " + r.status);
    return data;
  }

  /* textarea creste odata cu textul */
  function autosize(ta) {
    const fit = () => {
      if (!ta.offsetParent) return;
      ta.style.height = "auto";
      ta.style.height = ta.scrollHeight + 4 + "px";
    };
    ta.addEventListener("input", fit);
    fit();
    return fit;
  }

  /* ---------- gandurile ---------- */
  document.querySelectorAll(".journal").forEach((box) => {
    const view = box.querySelector(".journal-view");
    const text = box.querySelector(".notes");
    const form = box.querySelector(".journal-form");
    const ta = form.querySelector("textarea");
    const save = form.querySelector("[type=submit]");
    const cancel = form.querySelector(".journal-cancel");
    const status = form.querySelector(".journal-status");
    let saved = ta.value;
    const fit = autosize(ta);

    // textele lungi apar scurtate, cu desfacere pe loc
    const more = document.createElement("button");
    more.type = "button";
    more.className = "notes-more";
    text.after(more);
    const clamp = (on) => {
      text.classList.toggle("clamped", on);
      more.textContent = on ? "mai mult" : "mai puțin";
    };
    function measure() {
      if (view.hidden) return;
      clamp(true);
      const long = text.scrollHeight > text.clientHeight + 2;
      more.hidden = !long;
      if (!long) text.classList.remove("clamped");
    }
    more.addEventListener("click", () => clamp(!text.classList.contains("clamped")));
    text.addEventListener("click", () => {
      if (text.classList.contains("clamped")) clamp(false);
    });
    requestAnimationFrame(() => requestAnimationFrame(measure));

    function show(editing) {
      form.hidden = !editing;
      view.hidden = editing;
      cancel.hidden = !saved;
      if (editing) fit(); else measure();
    }

    box.querySelector(".journal-edit").addEventListener("click", () => {
      status.textContent = "";
      show(true);
      ta.focus();
    });
    cancel.addEventListener("click", () => { ta.value = saved; show(false); });

    form.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      save.disabled = true;
      status.textContent = "salvez…";
      try {
        const r = await post(box.dataset.url, { notes: ta.value });
        saved = ta.value = r.notes;
        text.textContent = r.notes;
        status.textContent = r.notes ? "" : "salvat";
        show(!r.notes);
      } catch (e) {
        status.textContent = "Nu am salvat: " + e.message;
      }
      save.disabled = false;
    });

    window.addEventListener("beforeunload", (ev) => {
      if (!form.hidden && ta.value.trim() !== saved.trim()) ev.preventDefault();
    });
  });

  /* ---------- lucrurile invatate: adaugare ---------- */
  document.querySelectorAll(".lesson-add").forEach((form) => {
    const ta = form.elements.body;
    const fit = autosize(ta);
    // Enter adauga punctul; Shift+Enter = rand nou
    ta.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" && !ev.shiftKey && !ev.isComposing) {
        ev.preventDefault();
        form.requestSubmit();
      }
    });
    form.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const btn = form.querySelector("button");
      if (btn.disabled) return;
      btn.disabled = true;
      try {
        const url = form.elements.day.value;
        const r = await post(url, { body: ta.value });
        const list = document.querySelector(`.lessons[data-add="${url}"]`);
        list.insertAdjacentHTML("beforeend", r.html);
        list.closest(".lesson-day")?.removeAttribute("hidden");
        ta.value = "";
        fit();
      } catch (e) {
        alert("Nu am salvat: " + e.message);
      }
      btn.disabled = false;
      ta.focus();
    });
  });

  /* ---------- editare si stergere (delegat: merge si pe randurile noi) ---------- */
  document.addEventListener("click", async (ev) => {
    const row = ev.target.closest(".lesson");
    if (!row) return;
    const span = row.querySelector(".lesson-text");

    if (ev.target.closest(".lesson-del")) {
      if (!confirm("Ștergi punctul?\n\n" + span.textContent)) return;
      try {
        await post(row.dataset.url, { body: "" });
        const group = row.closest(".lesson-group, .lesson-day");
        row.remove();
        if (group && !group.querySelector(".lesson")) group.hidden = true;
      } catch (e) {
        alert("Nu am șters: " + e.message);
      }
      return;
    }

    if (!ev.target.closest(".lesson-edit") || row.querySelector("textarea")) return;
    const ta = document.createElement("textarea");
    ta.value = span.textContent;
    ta.rows = 1;
    ta.setAttribute("aria-label", "Editează punctul");
    span.hidden = true;
    span.after(ta);
    autosize(ta);
    ta.focus();
    let busy = false;
    const close = () => { busy = true; ta.remove(); span.hidden = false; };
    async function commit() {
      if (busy) return;
      const v = ta.value.trim();
      if (!v || v === span.textContent) { close(); return; }
      busy = true;
      try {
        span.textContent = (await post(row.dataset.url, { body: v })).body;
        close();
      } catch (e) {
        alert("Nu am salvat: " + e.message);
        busy = false;
      }
    }
    ta.addEventListener("blur", commit);
    ta.addEventListener("keydown", (k) => {
      if (k.key === "Enter" && !k.isComposing) { k.preventDefault(); commit(); }
      if (k.key === "Escape") close();
    });
  });

  /* ---------- cautarea din pagina cu toate ---------- */
  const search = document.getElementById("lesson-search");
  if (search) {
    // fara diacritice si majuscule: "coltari" gaseste "Colțari"
    const norm = (s) => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
    search.addEventListener("input", () => {
      const q = norm(search.value.trim());
      let any = false;
      document.querySelectorAll(".lesson-group").forEach((g) => {
        const inTitle = norm(g.dataset.title).includes(q);
        let hits = 0;
        g.querySelectorAll(".lesson").forEach((l) => {
          const hit = inTitle || norm(l.querySelector(".lesson-text").textContent).includes(q);
          l.hidden = !hit;
          hits += hit;
        });
        g.hidden = !hits;
        any = any || hits > 0;
      });
      document.getElementById("lesson-none").hidden = any;
    });
  }
})();
