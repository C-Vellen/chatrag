/*
 * ingest_admin/static/ingest_admin/script_launcher.js
 * Bouton « scripter la sélection » : lance le scriptage en arrière-plan, puis affiche l'avancement
 * et le résultat (sans recharger la page). Nécessite task_progress.js, chargé avant.
 *
 * HTML attendu :
 *   <button type="button" id="add-script"
 *           data-add-url="{% url 'ingest_admin:script-add' %}"
 *           data-progress-url="{% url 'ingest_admin:script-progress' %}">Scripter la sélection</button>
 *   <p data-element="progress-message" aria-live="polite"></p>      messages
 *   <ul data-element="script-errors"></ul>                        (facultatif) détail des erreurs
 *   cases à cocher :  <input type="checkbox" name="doc_ids" value="{{ doc.id }}">
 *   lignes :          <tr id="{{ doc.id }}"> ... <span data-element="script-badge"></span> (facultatif)
 * Chaque ligne reçoit data-progress-message = NONE | WIP | READY | ERR (à styler en CSS).
 * Événement émis à la fin : "script:done" (detail = dernier avancement).
 */
(function () {
  "use strict";

  const CHECKED = 'input[name="doc_id"]:checked';
  const STORAGE_KEY = "ingest_admin.scriptBatch";
  const MAX_AGE_MS = 24 * 60 * 60 * 1000;          // un lot plus ancien n'est plus suivi
  const DEBUG_KEY = "ingest_admin.debug";
  const $ = (name) => document.querySelector('[data-element="' + name + '"]');
  const listDocuments = document.querySelector("#list-documents")
  let tracking = false;  
  const script_icons = {
    "NONE":   "script_none.svg",
    "READY":  "script_ready.svg",
    "ERR":    "script_error.svg",
    "WIP":    "script_spinner.svg"
  }      
  const line_colors = {                    
    "NONE":   "text-slate-700 bg-slate-100",
    "READY":  "text-slate-700 bg-emerald-50",
    "ERR":    "text-rose-700 bg-rose-50",
    "WIP":    "text-amber-700 bg-amber-50",
  }

  const hasKeys = (obj) =>
    obj !== null &&
    typeof obj === "object" &&
    !Array.isArray(obj) &&
    Object.keys(obj).length > 0;

  const allStatusClasses = Object.values(line_colors).flatMap((cls) => cls.split(" "));
  
  // un seul suivi à la fois (chargement + retour depuis le cache...)
 
  function debug(...args) {
    try { if (window.localStorage.getItem(DEBUG_KEY)) console.log("[task_launcher]", ...args); } catch (error) { /* silencieux */ }
  }

  // ---- Mémoire du lot en cours : { ids, summary, startedAt } -------------------------------------------
  // Absente ou illisible (navigation privée, stockage refusé) : le suivi marche, sans reprise.
  const memory = {
    read() {
      console.log(">memory read")
      try {
        const record = JSON.parse(window.localStorage.getItem(STORAGE_KEY));
        // if (record.synchro) { return record }
        const ids = [...new Set([...record.sc_ids, ...record.ch_ids])]
        console.log(">memory.read ids= ", ids)
        const valid = record.synchro | (
          record && Array.isArray(ids) && ids.length > 0
          && Number.isFinite(record.startedAt) && Date.now() - record.startedAt <= MAX_AGE_MS);
        console.log(">memory.read record= ", record)
        console.log(">memory.read valid= ", valid)
        if (!valid) { this.clear(); return null; }
        return record;
      } catch (error) {
        console.log(">memory read error= ", error)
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

  function progress_message(record, progress, finish){
    console.log(">>>>>>>>> progress_message: ", record.synchro, finish)

    // const head = finish? "Synchronisation terminée" : "Synchronisation en cours"
    const to_script = (record.sc_ids.length > 0)
    const to_ingest = (record.ch_ids.length > 0)
    let head = ""
    let msg = ""
    let script = ""
    console.log("to_script",  to_script)
    console.log("to_ingest",  to_ingest)

    head = finish? "Scriptage terminé" : "Scriptage en cours"
    msg = `${progress.sc_ready} scripté(s) sur ${progress.total} document(s)`;

    if (!record.synchro & progress.total === 0) {return}
    if (record.synchro) {
      head = finish? "Synchronisation terminée" : "Synchronisation en cours"
      script = progress.sc_statuses ? `, ${progress.sc_ready} scripté(s) sur ${progress.total} document(s).` : "."
      msg = `${record.created} nouveau(x) document(s), ${record.updated} modifié(s), ${record.unchanged} inchangé(s)${script}`

    } else if (to_script & !to_ingest) {
      head = finish? "Scriptage terminé" : "Scriptage en cours"
      msg = `${progress.sc_ready} scripté(s) sur ${progress.total} document(s)`;

    } else {
      head = finish? "Ingestion terminée" : "Ingestion en cours"
      msg = `${progress.sc_ready} scripté(s), ${progress.ch_ready} ingéré(s) sur ${progress.total} document(s)`;
    };
    console.log(">>>>>>>>>>>>>>>>>>", `${head} : ${msg}`)
    return (`${head} : ${msg}`)
  }
  

  function say(text, level) {
    const element = $("progress-message");
    const closeMessage = $("clear-message")
    if (!element) return;
    element.textContent = text;
    element.dataset.level = level || "info";      // info | warn | error | success
    if (closeMessage) closeMessage.textContent = "OK";
  }

  function clearMessage() {
    const element = $("progress-message");
    const list = $("script-errors");
    const closeMessage = $("clear-message");
    if (element) element.textContent = "";
    if (list) list.replaceChildren();
    if (closeMessage) closeMessage.textContent = "";

  }

  function showErrors(progress) {
    const list = $("script-errors");
    const closeMessage = $("clear-message")
    if (!list) return;
    list.replaceChildren(...Object.entries(progress.errors || {}).map(([id, message]) => {
      const item = document.createElement("li");
      item.textContent = (progress.error_titles && progress.error_titles[id] || id) + " : " + message;
      if (closeMessage) closeMessage.textContent = "OK";
      return item;
    }));
  }

  function clearMessage() {
    const element = $("progress-message");
    const list = $("script-errors");
    const closeMessage = $("clear-message");
    if (element) element.textContent = "";
    if (list) list.replaceChildren();
    if (closeMessage) closeMessage.textContent = "";
  }




  function markRows(progress) {
    console.log(">markRows - progress ", progress)
    console.log(">markRows - progress.sc_statuses: ", progress.sc_statuses)
    if (progress.sc_statuses) {
      Object.entries(progress.sc_statuses).forEach(([id, newStatus]) => {
        console.log("markRows-scripts | ", id, newStatus)
        const row = document.getElementById(id)
        if (!row) return;
        const statusCell = row.querySelector("td button[data-script-status]");
        if (!statusCell) return;
        statusCell.dataset.scriptStatus = newStatus;
        const scriptIcon = statusCell.querySelector("img")
        scriptIcon.src = `/static/docviewer/icons/${script_icons[newStatus]}`
      })
    };
    if (progress.ch_statuses) {
      Object.entries(progress.ch_statuses).forEach(([id, newStatus]) => {
        console.log("markRows-chunks | ", id, newStatus, progress.nb_chunks[id])
        const row = document.getElementById(id)
        if (!row) return;
        const statusCell = row.querySelector("td button[data-chunks-status]");
        if (!statusCell) return;
        console.log(">markRows - text: ", statusCell.querySelector(".nb-chunks").textContent)
        statusCell.querySelector(".nb-chunks").textContent = ""
        statusCell.querySelector(".obso-chunks").textContent = ""
        statusCell.querySelector("img").src = ""
        if (newStatus == "NONE") {statusCell.querySelector(".nb-chunks").textContent = "-"}
        if (newStatus == "READY") {statusCell.querySelector(".nb-chunks").textContent = progress.nb_chunks[id]}
        if (newStatus == "ERR") {statusCell.querySelector(".obso-chunks").textContent = "error"}
        if (newStatus == "WIP") {statusCell.querySelector("img").src = "/static/docviewer/icons/bouncing_points.svg"} 
        row.classList.remove(...allStatusClasses);
        row.classList.add(...line_colors[newStatus].split(" "));
      })
    };
  }


  // ---- Suivi d'un lot (au lancement, ou à la reprise après un changement de page) ----------------------
  function track(button, record, resumed) {
    console.log("[in track] record = ", record)
    if (!window.ScriptProgress) {
      console.warn("script_launcher.js : task_progress.js n'est pas chargé sur cette page.");
      say("Le suivi est indisponible : task_progress.js n'est pas chargé sur cette page.", "error");
      button.disabled = false;
      return;
    }
    // Un lot mémorisé par une ancienne version (ou une réponse sans résumé) n'a pas de texte de lancement.
    const summary = record.summary || (`Scriptage de ${record.sc_ids.length}, ingestion de ${record.ch_ids.length} document(s)`);
    let updates = 0;
    tracking = true;
    button.disabled = true;
    const ids = [...new Set([...record.sc_ids, ...record.ch_ids])]

    ScriptProgress.start(ids, {
      url: button.dataset.progressUrl,
      onUpdate(progress) {
        updates += 1;
        markRows(progress);
        say(`${progress_message(record, progress, false)}.`)
        console.log(">onUpDate progress: ", progress)
      },      
      onDone(progress) {
        markRows(progress)
        memory.clear();                              // le résultat a été montré : plus rien à reprendre
        button.disabled = false;
        listDocuments.querySelectorAll(CHECKED).forEach((box) => {box.checked=false})
        const checkAll = document.querySelector('#check-all input[type="checkbox"]');
          if (checkAll) {
            checkAll.checked = false;
          }
        showErrors(progress);
        const away = resumed && updates <= 1;       // déjà fini au retour sur la page
        const error_msg = progress.error ? ", " + progress.error + " en erreur." : "."
        say(`${progress_message(record, progress, true)}${error_msg}`)
        document.dispatchEvent(new CustomEvent("script:done", { detail: progress }));
      },
      onGiveUp() {
        // La mémoire est conservée : recharger la page reprend le suivi.
        say("Le suivi est interrompu (serveur injoignable). Recharger la page pour le reprendre.", "error");
        tracking = false;
        button.disasbled = false;
      },
    });

  }
  // --- FONCTION PRINCIPALES : synchro, lauch et resume
  // 1- synchro:  envoie request.POST(source_id, update, script) vers le backend (task_API)
  async function synchro(button) {
    const source_id = button.dataset.source
    const checkUpdate = document.querySelector('input[type="checkbox"][data-update]');
    const checkScript = document.querySelector('input[type="checkbox"][data-script]');
    console.log("source_ids: ", source_id)
    if (!source_id) { say("Aucune source sélectionnée.", "warn"); return; }

    button.disabled = true;
    showErrors({});
    say("Synchronisation en cours …");

    console.log("> synchro")

    let result;
    try {
;     const body = new FormData();
      body.append("source_id", source_id)
      body.append("script", checkScript?.checked ? "true" : "false");
      body.append("update", checkUpdate?.checked ? "true" : "false");
      console.log("script= ", checkScript.checked )
      const response = await fetch(button.dataset.addUrl, {
        method: "POST", body, credentials: "same-origin", headers: { "X-CSRFToken": csrfToken() },
      });
      if (!response.ok) throw new Error("HTTP " + response.status);
      result = await response.json();
      // window.location.reload()

      console.log("result= ", result)

    } catch (error) {
      say("La synchronisation n'a pas pu être lancé : " + error.message, "error");
      button.disabled = false;
      return;
    }
    console.log("record : ")

    const record = {
      synchro: true, 
      success:result.success, 
      created: result.created, 
      updated: result.updated,
      unchanged: result.unchanged,
      removed:result.removed,
      scripted: result.scripted,
      sc_ids: result.script_queued, 
      ch_ids: result.ingest_queued, 
      summary: result.summary, 
      startedAt: Date.now() 
    }
    memory.write(record)
    window.location.reload()
  }

  // 2- launch : envoie request.POST(doc_ids) vers le backend (task_API) et lance le tracking (fonction track) 
  async function launch(button) {
    const ids = Array.from(listDocuments.querySelectorAll(CHECKED)).map((box) => box.value);
    console.log("ids: ", ids)
    if (ids.length === 0) { say("Aucun document sélectionné.", "warn"); return; }

    button.disabled = true;
    showErrors({});
    say("Lancement du scriptage…");

    console.log("> launch")

    let result;
    try {
      const body = new FormData();
      console.log("url:", button.dataset.addUrl)
      ids.forEach((id) => body.append("doc_ids", id));
      const response = await fetch(button.dataset.addUrl, {
        method: "POST", body, credentials: "same-origin", headers: { "X-CSRFToken": csrfToken() },
      });
      if (!response.ok) throw new Error("HTTP " + response.status);
      result = await response.json();
      // window.location.reload()

      console.log("result= ", result)

    } catch (error) {
      say("Le scriptage n'a pas pu être lancé : " + error.message, "error");
      button.disabled = false;
      return;
    }

    if (result.script_queued.length === 0 & result.ingest_queued.length === 0) {
      say(result.summary, Object.keys(result.enqueue_errors || {}).length ? "error" : "info");
      button.disabled = false;
      return;
    }

    // si `summary` absent : texte de repli.
    const summary = result.summary || (`${result.script_queued.length} scripts / ${result.script_queued.length} ingestions`);
    const record = { 
      synchro: false,
      sc_ids: result.script_queued, 
      ch_ids: result.ingest_queued, 
      summary: summary, 
      startedAt: Date.now() 
    };
    debug("lot lancé et mémorisé", record);
    memory.write(record);                            // de quoi reprendre le suivi si la page change
    console.log("record: ", record)
    // say(record.summary);
    // markRows(Object.fromEntries(record.ids.map((id) => [id, "WIP"])));
    track(button, record, false);
  }
  // ---- Reprise à l'ouverture de la page -----------------------------------------------------------------
  // task_progress.js peut être chargé APRÈS ce fichier (ordre des balises, defer, async) : on l'attend.
  function whenProgressReady(callback, tries = 60) {
    if (window.ScriptProgress) { callback(); return; }
    if (tries <= 0) {                                       // task_progress.js ne vient jamais : on le dit
      console.warn("script_launcher.js : task_progress.js n'est pas chargé sur cette page, la reprise est impossible.");
      say("Le suivi est indisponible : task_progress.js n'est pas chargé sur cette page.", "error");
      return;
    }
    setTimeout(() => whenProgressReady(callback, tries - 1), 50);
  }
  // 2- resume 
  function resume() {
    if (tracking) { debug("reprise ignorée : un suivi est déjà en cours"); return; }
    const button = document.getElementById("add-script");
    console.log(">resume > button= ", button)
    if (!button || !button.dataset.progressUrl) {
      debug("pas de reprise : aucun bouton #add-script avec data-progress-url sur cette page");
      return;                                               // page sans bouton : rien à reprendre
    }
    const record = memory.read();
    console.log(">resume record: ", record)
    if (!record) { debug("pas de reprise : aucun lot mémorisé (ou lot périmé / illisible)"); return; }
    debug("reprise du lot", button, record);
    say("Reprise du suivi du scriptage…");
    whenProgressReady(() => track(button, record, true));
  }


  // --- EVENEMENTS D'ACTIVATION :
  // 1- click sur bouton "ad-script" ou "ingest-docuement" -> déclenche "launch"
  document.addEventListener("click", (event) => {
    const button = event.target.closest("button")
    if (button && !button.disabled) {
      if (button.classList.contains("synchro")) {
        synchro(button);
      } else if (button.classList.contains("update-documents")) {
        launch(button);
      } else if (button.dataset.element == "clear-message") {
        clearMessage();
      }
    }
  });
  // 2- restauration de la page sans la recharger (depuis le cache du navigateur...) -> déclenche "resume"
  window.addEventListener("pageshow", (event) => {
    console.log("Réouverture de la page")
    if (event.persisted) resume(); 
  });
  
  window.ScriptLauncher = { resume };                      // pour une page dont le HTML est injecté après coup
  // 3- rechargement de" la page -> déclenche "resume"
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", resume);
  else resume();

})();