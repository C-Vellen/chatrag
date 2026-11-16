/*
 * ingest_admin/static/ingest_admin/script_launcher.js
 * Bouton « scripter la sélection » : lance le scriptage en arrière-plan, puis affiche l'avancement
 * et le résultat (sans recharger la page). Nécessite script_progress.js, chargé avant.
 *
 * HTML attendu :
 *   <button type="button" id="script-selected"
 *           data-add-url="{% url 'ingest_admin:script-add' %}"
 *           data-progress-url="{% url 'ingest_admin:script-progress' %}">Scripter la sélection</button>
 *   <p data-element="script-status" aria-live="polite"></p>      messages
 *   <ul data-element="script-errors"></ul>                        (facultatif) détail des erreurs
 *   cases à cocher :  <input type="checkbox" name="doc_ids" value="{{ doc.id }}">
 *   lignes :          <tr id="{{ doc.id }}"> ... <span data-element="script-badge"></span> (facultatif)
 * Chaque ligne reçoit data-script-status = NONE | WIP | READY | ERR (à styler en CSS).
 * Événement émis à la fin : "script:done" (detail = dernier avancement).
 */
// (function () {
  // "use strict";

  const CHECKED = 'input[name="doc_id"]:checked';
  const LABELS = { NONE: "pas de script", WIP: "script en cours", READY: "script prêt", ERR: "erreur de script" };
  const STORAGE_KEY = "ingest_admin.scriptBatch";
  const MAX_AGE_MS = 24 * 60 * 60 * 1000;          // un lot plus ancien n'est plus suivi
  const DEBUG_KEY = "ingest_admin.debug";
  const $ = (name) => document.querySelector('[data-element="' + name + '"]');
  const listDocuments = document.querySelector("#list-documents")
  
  function debug(...args) {
    try { if (window.localStorage.getItem(DEBUG_KEY)) console.log("[script_launcher]", ...args); } catch (error) { /* silencieux */ }
  }

  // ---- Mémoire du lot en cours : { ids, summary, startedAt } -------------------------------------------
  // Absente ou illisible (navigation privée, stockage refusé) : le suivi marche, sans reprise.
  const memory = {
    read() {
      try {
        const record = JSON.parse(window.localStorage.getItem(STORAGE_KEY));
        const valid = record && Array.isArray(record.ids) && record.ids.length > 0
          && Number.isFinite(record.startedAt) && Date.now() - record.startedAt <= MAX_AGE_MS;
        if (!valid) { this.clear(); return null; }
        return record;
      } catch (error) {
        this.clear();
        return null;
      }
    },
    write(record) { try { window.localStorage.setItem(STORAGE_KEY, JSON.stringify(record)); } catch (error) { /* sans reprise */ } },
    clear() { try { window.localStorage.removeItem(STORAGE_KEY); } catch (error) { /* rien à effacer */ } },
  };

  function csrfToken() {
    const field = document.querySelector('input[name="csrfmiddlewaretoken"]');
    if (field) return field.value;
    const cookie = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
    return cookie ? decodeURIComponent(cookie[1]) : "";
  }

  function say(text, level) {
    const element = $("script-status");
    if (!element) return;
    element.textContent = text;
    element.dataset.level = level || "info";      // info | warn | error | success
  }

  function showErrors(progress) {
    const list = $("script-errors");
    if (!list) return;
    list.replaceChildren(...Object.entries(progress.errors || {}).map(([id, message]) => {
      const item = document.createElement("li");
      item.textContent = (progress.error_titles && progress.error_titles[id] || id) + " : " + message;
      return item;
    }));
  }

  function markRows(statuses) {
    Object.entries(statuses || {}).forEach(([id, status]) => {
      const row = document.getElementById(id);
      if (!row) return;
      row.dataset.scriptStatus = status;
      const badge = row.querySelector('[data-element="script-badge"]');
      if (badge) badge.textContent = LABELS[status] || status;
    });
  }


  // ---- Suivi d'un lot (au lancement, ou à la reprise après un changement de page) ----------------------
  function track(button, record, resumed) {
    if (!window.ScriptProgress) {
      console.warn("script_launcher.js : script_progress.js n'est pas chargé sur cette page.");
      say("Le suivi est indisponible : script_progress.js n'est pas chargé sur cette page.", "error");
      button.disabled = false;
      return;
    }
    // Un lot mémorisé par une ancienne version (ou une réponse sans résumé) n'a pas de texte de lancement.
    const summary = record.summary || ("Scriptage lancé pour " + record.ids.length + " document(s).");
    let updates = 0;
    tracking = true;
    button.disabled = true;
    ScriptProgress.start(record.ids, {
      url: button.dataset.progressUrl,
      onUpdate(progress) {
        updates += 1;
        markRows(progress.statuses);
        // Le résumé du lancement (documents ignorés...) reste affiché pendant le suivi.
        say(record.summary + " Avancement : " + (progress.ready + progress.error) + " / " + progress.total + " terminé(s)…");
      },
      onDone(progress) {
        memory.clear();                              // le résultat a été montré : plus rien à reprendre
        button.disabled = false;
        if (progress.total === 0) { say(""); return; }   // les documents du lot n'existent plus
        showErrors(progress);
        const away = resumed && updates <= 1;       // déjà fini au retour sur la page
        say(
          (away ? "Scriptage terminé pendant ton absence : " : "Scriptage terminé : ") + progress.ready + " réussi(s)" +
            (progress.error ? ", " + progress.error + " en erreur." : "."),
          progress.error ? "warn" : "success",
        );
        document.dispatchEvent(new CustomEvent("script:done", { detail: progress }));
      },
      onGiveUp() {
        // La mémoire est conservée : recharger la page reprend le suivi.
        say("Le suivi est interrompu (serveur injoignable). Recharge la page pour le reprendre.", "error");
        tracking = false;
        button.disasbled = false;
      },
    });
  }



  async function script_launch(button) {
    const ids = Array.from(listDocuments.querySelectorAll(CHECKED)).map((box) => box.value);
    console.log("ids: ", ids)
    if (ids.length === 0) { say("Aucun document sélectionné.", "warn"); return; }

    button.disabled = true;
    showErrors({});
    say("Lancement du scriptage…");
    console.log("> script_launch")

    let result;
    try {
      const body = new FormData();
      ids.forEach((id) => body.append("doc_ids", id));
      const response = await fetch(button.dataset.addUrl, {
        method: "POST", body, credentials: "same-origin", headers: { "X-CSRFToken": csrfToken() },
      });
      if (!response.ok) throw new Error("HTTP " + response.status);
      result = await response.json();
      console.log("result= ", result)

    } catch (error) {
      say("Le scriptage n'a pas pu être lancé : " + error.message, "error");
      button.disabled = false;
      return;
    }

    if (result.queued.length === 0) {
      say(result.summary, Object.keys(result.enqueue_errors || {}).length ? "error" : "info");
      button.disabled = false;
      return;
    }

    // si `summary` absent : texte de repli.
    const summary = result.summary || ("Scriptage lancé pour " + result.queued.length + " document(s).");
    const record = { ids: result.queued, summary: result.summary, startedAt: Date.now() };
    debug("lot lancé et mémorisé", record);
    memory.write(record);                            // de quoi reprendre le suivi si la page change
    console.log("record.summary: ", record.summary)
    console.log("record: ", record)
    say(record.summary);
    markRows(Object.fromEntries(record.ids.map((id) => [id, "WIP"])));
    track(button, record, false);

    // say(result.summary);
    // markRows(Object.fromEntries(result.queued.map((id) => [id, "WIP"])));
    // ScriptProgress.start(result.queued, {
    //   url: button.dataset.progressUrl,
    //   onUpdate(progress) {
    //     markRows(progress.statuses);
    //     // Le résumé du lancement (documents ignorés...) reste affiché pendant le suivi.
    //     say(result.summary + " Avancement : " + (progress.ready + progress.error) + " / " + progress.total + " terminé(s)…");
    //   },
    //   onDone(progress) {
    //     showErrors(progress);
    //     say(
    //       "Scriptage terminé : " + progress.ready + " réussi(s)" +
    //         (progress.error ? ", " + progress.error + " en erreur." : "."),
    //       progress.error ? "warn" : "success",
    //     );
    //     button.disabled = false;
    //     document.dispatchEvent(new CustomEvent("script:done", { detail: progress }));
    //   },
    //   onGiveUp() {
    //     say("Le suivi est interrompu (serveur injoignable). Recharge la page pour voir l'état des documents.", "error");
    //     button.disabled = false;
    //   },
    // });
  }

  // ---- Reprise à l'ouverture de la page -----------------------------------------------------------------
  function resume() {
    if (tracking) { debug("reprise ignorée : un suivi est déjà en cours"); return; }
    const button = document.getElementById("script-selected");
    if (!button || !button.dataset.progressUrl) {
      debug("pas de reprise : aucun bouton #script-selected avec data-progress-url sur cette page");
      return;                                               // page sans bouton : rien à reprendre
    }
    const record = memory.read();
    if (!record) { debug("pas de reprise : aucun lot mémorisé (ou lot périmé / illisible)"); return; }
    debug("reprise du lot", record);
    say("Reprise du suivi du scriptage…");
    whenProgressReady(() => track(button, record, true));
  }

  // document.addEventListener("click", (event) => {
  //   const button = event.target.closest("#script-selected");
  //   if (button && !button.disabled) launch(button);
  // });

  // Retour par les boutons « précédent / suivant » : le navigateur peut restaurer la page depuis son cache
  // sans la recharger ; on reprend alors le suivi s'il n'est pas déjà actif.
  window.addEventListener("pageshow", (event) => { if (event.persisted) resume(); });
  window.ScriptLauncher = { resume };                      // pour une page dont le HTML est injecté après coup

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", resume);
  else resume();












  // document.addEventListener("click", (event) => {
  //   const button = event.target.closest("#script-selected");
  //   console.log("script button= ", button)
  //   if (button && !button.disabled) script_launch(button);
  // });

  

// })();

