/*
 * ingest_admin/static/ingest_admin/script_progress.js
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

  function start(ids, options) {
    const { url, interval = 2000, onUpdate = () => {}, onDone = () => {}, onError = () => {} } = options;
    let stopped = false;
    let timer = null;
    let failures = 0;
    if (!ids || ids.length === 0) { onDone({ total: 0, ready: 0, running: 0, error: 0, none: 0, finished: true, errors: {} }); return { stop() {} }; }

    async function poll() {
      if (stopped) return;
      try {
        const response = await fetch(url + "?ids=" + encodeURIComponent(ids.join(",")), { credentials: "same-origin" });
        if (!response.ok) throw new Error("HTTP " + response.status);
        const progress = await response.json();
        failures = 0;
        onUpdate(progress);
        if (progress.finished) { stopped = true; onDone(progress); return; }
      } catch (error) {
        failures += 1;
        onError(error);
        if (failures >= MAX_FAILURES) { stopped = true; return; }
      }
      timer = setTimeout(poll, interval);
    }
    poll();
    return { stop() { stopped = true; clearTimeout(timer); } };
  }

  window.ScriptProgress = { start };
})();
