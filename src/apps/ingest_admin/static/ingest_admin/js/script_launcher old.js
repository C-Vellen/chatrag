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
  const $ = (name) => document.querySelector('[data-element="' + name + '"]');
  const listDocuments = document.querySelector("#list-documents")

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

    say(result.summary);
    markRows(Object.fromEntries(result.queued.map((id) => [id, "WIP"])));
    ScriptProgress.start(result.queued, {
      url: button.dataset.progressUrl,
      onUpdate(progress) {
        markRows(progress.statuses);
        // Le résumé du lancement (documents ignorés...) reste affiché pendant le suivi.
        say(result.summary + " Avancement : " + (progress.ready + progress.error) + " / " + progress.total + " terminé(s)…");
      },
      onDone(progress) {
        showErrors(progress);
        say(
          "Scriptage terminé : " + progress.ready + " réussi(s)" +
            (progress.error ? ", " + progress.error + " en erreur." : "."),
          progress.error ? "warn" : "success",
        );
        button.disabled = false;
        document.dispatchEvent(new CustomEvent("script:done", { detail: progress }));
      },
      onGiveUp() {
        say("Le suivi est interrompu (serveur injoignable). Recharge la page pour voir l'état des documents.", "error");
        button.disabled = false;
      },
    });
  }

  // document.addEventListener("click", (event) => {
  //   const button = event.target.closest("#script-selected");
  //   console.log("script button= ", button)
  //   if (button && !button.disabled) script_launch(button);
  // });

  

// })();

