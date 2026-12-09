/*
 * docviewer/static/docviewer/readers/markdown.js
 * Document Markdown mis en forme (marked) dans une zone défilante. On affiche le FICHIER d'origine
 * (data.file_url) : le texte du script a perdu la mise en forme. Pas de surbrillance, comme avant.
 * Données lues : title, file_url (sinon text_url), char_start, char_end.
 *
 * Sécurité : le HTML produit par `marked` n'est pas assaini. Il passe par DOMPurify s'il est chargé
 * (recommandé : <script src=".../purify.min.js">). Sans DOMPurify, le texte est affiché brut.
 */
(function () {
  "use strict";

  let loadToken = 0;
  let warned = false;

  const el = (panel, name) => panel.querySelector('[data-element="' + name + '"]');

  function render(panel, text) {
    const viewer = el(panel, "viewer");
    if (window.marked && window.DOMPurify) {
      viewer.innerHTML = DOMPurify.sanitize(marked.parse(text));
    } else {
      if (!warned) {
        warned = true;
        console.warn("DocViewer markdown : marked et DOMPurify sont requis pour la mise en forme ; texte brut affiché.");
      }
      viewer.textContent = text;
    }
    el(panel, "container").style.height = `${Math.round(window.innerHeight * 0.7)}px`;   // une « page » lisible
    viewer.scrollTop = 0;
  }

  DocViewer.register("markdown", {
    async open(panel, data) {
      const token = ++loadToken;
      el(panel, "title").textContent = data.title || "";
      el(panel, "indexing").textContent = data.size? `${data.size} car.` : "";
        data.char_end != null ? `Index: ${data.char_start} → ${data.char_end}` : "";
      const viewer = el(panel, "viewer");
      const url = DocViewer.safeUrl(data.file_url || data.text_url);
      if (!url) { viewer.textContent = "Document indisponible."; return; }

      viewer.textContent = "Chargement…";
      let text;
      try {
        const response = await fetch(url, { credentials: "same-origin" });
        if (!response.ok) throw new Error(response.status);
        text = await response.text();
      } catch (error) {
        if (token === loadToken) viewer.textContent = "Document illisible.";
        return;
      }
      if (token === loadToken) render(panel, text);
    },

    close(panel) {
      loadToken++;
      el(panel, "viewer").replaceChildren();
    },
  });
})();
