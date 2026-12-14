/*
 * docviewer/static/docviewer/readers/text.js
 * Texte brut dans une zone défilante ; l'extrait cité (data.char_start → data.char_end) est surligné
 * et ramené au centre. Le texte affiché est celui du SCRIPT (data.text_url) : c'est lui qui sert de
 * base aux positions des chunks. Sans text_url, on affiche le fichier d'origine sans surlignage.
 * Données lues : title, text_url, file_url, char_start, char_end.
 */
(function () {
  "use strict";

  let loadToken = 0;         // ignore la réponse d'un chargement devenu obsolète

  const el = (panel, name) => panel.querySelector('[data-element="' + name + '"]');

  function scrollToHighlight(viewer) {
    const mark = viewer.querySelector("mark");
    if (!mark) return;
    // Centre l'extrait dans la fenêtre de défilement
    const viewerRect = viewer.getBoundingClientRect();
    const markRect = mark.getBoundingClientRect();
    const offset = markRect.top - viewerRect.top - viewer.clientHeight / 2 + markRect.height / 2;
    const top = viewer.scrollTop + offset;
    if (viewer.scrollTo) viewer.scrollTo({ top, behavior: "smooth" });
    else viewer.scrollTop = top;
  }

  function render(panel, text, data) {
    const viewer = el(panel, "viewer");
    const start = Number(data.char_start);
    const end = Number(data.char_end);
    const highlight = Boolean(data.file) && Number.isInteger(start) && Number.isInteger(end)
      && start >= 0 && end > start && start < text.length;
    console.log("highlight= ", highlight)


    if (highlight) {
      // avant / extrait / après : des nœuds texte, jamais de HTML (le contenu ne peut rien injecter)
      const mark = document.createElement("mark");
      mark.className = "bg-focuscolor-line text-gray-900 rounded px-0.5";
      mark.textContent = text.slice(start, end);
      viewer.replaceChildren(
        document.createTextNode(text.slice(0, start)),
        mark,
        document.createTextNode(text.slice(end)),
      );
      el(panel, "indexing").textContent = `Index: ${start} → ${end}`;
    } else {
      viewer.textContent = text;
      const size = end - start;
      el(panel, "indexing").textContent = size? `${size} car.` : "";
    }
    // Hauteur de la zone = environ une « page » lisible, d'après la fenêtre
    el(panel, "container").style.height = `${Math.round(window.innerHeight * 0.7)}px`;
    scrollToHighlight(viewer);
  }

  DocViewer.register("text", {
    async open(panel, data) {
      const token = ++loadToken;
      console.log("data text : ",  data);
      el(panel, "title").textContent = data.title || "";
      const start = data.char_start? `${data.char_start}` : "";
      const end = data.char_end ? `${data.char_end}` : "";
      console.log(start, end)
      el(panel, "indexing").textContent = `index: ${start} \u2192 ${end}`;
      const viewer = el(panel, "viewer");
      const url = DocViewer.safeUrl(data.file_url || data.url || data.file);
      console.log("viewer= ", viewer)
      console.log("url= ", url)
      if (!url) { viewer.textContent = "Texte indisponible."; return; }

      viewer.textContent = "Chargement…";
      let text;
      try {
        const response = await fetch(url, { credentials: "same-origin" });
        if (!response.ok) throw new Error(response.status);
        text = await response.text();
      } catch (error) {
        if (token === loadToken) viewer.textContent = "Texte illisible.";
        return;
      }
      if (token === loadToken) render(panel, text, data);
    },

    close(panel) {
      loadToken++;
      el(panel, "viewer").replaceChildren();
    },
  });
})();
