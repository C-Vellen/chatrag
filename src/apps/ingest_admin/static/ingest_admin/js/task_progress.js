/*
 * ingest_admin/static/ingest_admin/task_progress.js
 * Suivi du scriptage en arrière-plan : interroge la vue `script-progress` jusqu'à la fin.
 *
 *   const result = await fetch(addUrl, { method: "POST", body: formData, ... }).then(r => r.json());
 *   ScriptProgress.start(result.queued, {
 *     url: progressUrl,
 *     onUpdate: (p) => { bar.value = p.ready + p.error; bar.max = p.total; },
 *     onDone:   (p) => { ... p.errors : { id: message } ... },
 *   });
 */
(function () {
  "use strict";

  const MAX_FAILURES = 5;            // échecs réseau consécutifs avant d'abandonner
  const MAX_POLLS = 100; // Arrêt automatique après 120 appels
  let pollCount = 0;

  function start(ids, options) {
    const { url, interval = 2000, onUpdate = () => {}, onDone = () => {}, onError = () => {} } = options;
    console.log("task_progress: start")
    let stopped = false;
    let timer = null;
    let failures = 0;
    if (!ids || ids.length === 0) { onDone({ total: 0, sc_ready: 0, ch_ready: 0, sc_running: 0, ch_running: 0, error: 0, none: 0, finished: true, errors: {} }); return { stop() {} }; }

    async function poll() {
      if (stopped) return;
      pollCount += 1
      console.log(">progres: URL = ", url)
      console.log(">progres: pollCount= ", pollCount)

      try {
        const response = await fetch(url + "?ids=" + encodeURIComponent(ids.join(",")), { credentials: "same-origin" });
        if (!response.ok) throw new Error("HTTP " + response.status);
        const progress = await response.json();
        console.log(">progres: progress= ", progress)

        failures = 0;
        onUpdate(progress);
        if (progress.finished || pollCount >= MAX_POLLS) { console.log("STOP !"); stopped = true; onDone(progress); return; }
      } catch (error) {
        failures += 1;
        onError(error);
        if (failures >= MAX_FAILURES) { stopped = true; return; }
      }
      if (!stopped) {
        timer = setTimeout(poll, interval);
      }
    }
    console.trace("Démarrage polling", ids)
    poll();
    return { stop() { stopped = true; clearTimeout(timer); } };
  }

  window.ScriptProgress = { start };
})();
