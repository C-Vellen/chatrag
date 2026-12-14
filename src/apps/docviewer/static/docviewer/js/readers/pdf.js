/*
 * docviewer/static/docviewer/readers/pdf.js
 * PDF dessiné page par page avec PDF.js (pdfjsLib, PDF_WORKER_URL : définis par la page), avec
 * pagination et défilement jusqu'à la page citée (data.page).
 * Données lues : title, file_url, page, page_count.
 */
(function () {
  "use strict";

  if (window.pdfjsLib && typeof PDF_WORKER_URL !== "undefined") {
    pdfjsLib.GlobalWorkerOptions.workerSrc = PDF_WORKER_URL;
  }

  let pdfDoc = null;         // document PDF.js ouvert
  let currentPage = 1;
  let active = null;         // panneau affiché
  let renderToken = 0;       // invalide un rendu devenu obsolète (autre document, fermeture, redimensionnement)
  let resizeTimer = null;

  const el = (panel, name) => panel.querySelector('[data-element="' + name + '"]');

  function destroyDoc(doc) {
    try { if (doc && doc.destroy) doc.destroy(); } catch (e) { /* déjà détruit */ }
  }

  // Dessine toutes les pages, la largeur du lecteur donnant l'échelle. Renvoie false si le rendu est devenu obsolète.
  async function renderAllPages(panel, doc, token) {
    const viewer = el(panel, "viewer");
    const container = el(panel, "container");
    viewer.replaceChildren();

    for (let i = 1; i <= doc.numPages; i++) {
      const page = await doc.getPage(i);
      // if (token !== renderToken) return false;
      const natural = page.getViewport({ scale: 1 });
      const availableWidth = viewer.clientWidth - 32;          // 32 px = padding p-4 × 2
      const viewport = page.getViewport({ scale: availableWidth / natural.width });

      // Hauteur du conteneur = hauteur d'une page + marge
      if (i === 1) container.style.height = `${viewport.height + 32}px`;

      const wrapper = document.createElement("div");
      wrapper.dataset.page = String(i);
      wrapper.className = "w-full";
      const canvas = document.createElement("canvas");
      canvas.width = viewport.width;
      canvas.height = viewport.height;
      canvas.className = "w-full shadow-md";
      wrapper.append(canvas);
      viewer.append(wrapper);

      await page.render({ canvasContext: canvas.getContext("2d"), viewport }).promise;
      if (token !== renderToken) return false;
    }
    return true;
  }

  function scrollToPage(panel, number) {
    currentPage = number;
    el(panel, "current-page").textContent = number;
    const viewer = el(panel, "viewer");
    const target = viewer.querySelector('[data-page="' + number + '"]');
    if (!target) return;
    const top = target.offsetTop - viewer.offsetTop;
    if (viewer.scrollTo) viewer.scrollTo({ top, behavior: "smooth" });
    else viewer.scrollTop = top;
  }

  function changePage(panel, delta) {
    if (!pdfDoc) return;
    scrollToPage(panel, Math.min(Math.max(currentPage + delta, 1), pdfDoc.numPages));
  }

  // Met à jour le numéro de page pendant le défilement
  function followScroll(panel) {
    const viewer = el(panel, "viewer");
    viewer.onscroll = () => {
      const viewerTop = viewer.getBoundingClientRect().top;
      for (const wrapper of viewer.querySelectorAll("[data-page]")) {
        if (wrapper.getBoundingClientRect().top >= viewerTop - 50) {
          currentPage = Number(wrapper.dataset.page);
          el(panel, "current-page").textContent = currentPage;
          break;
        }
      }
    };
  }

  function release() {
    destroyDoc(pdfDoc);
    pdfDoc = null;
  }

  window.addEventListener("resize", () => {
    if (!pdfDoc || !active || active.hidden) return;
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(async () => {
      const token = ++renderToken;
      if (await renderAllPages(active, pdfDoc, token)) scrollToPage(active, currentPage);
    }, 200);
  });

  DocViewer.register("pdf", {
    async open(panel, data) {
      const token = ++renderToken;
      console.log("data: ", data)
      active = panel;
      release();
      const viewer = el(panel, "viewer");
      viewer.replaceChildren();
      el(panel, "title").textContent = data.title || "";
      el(panel, "current-page").textContent = data.page || 1;
      el(panel, "total-pages").textContent = data.page_count || "?";

      const url = DocViewer.safeUrl(data.file_url || data.file || data.url);
      if (!url) { viewer.textContent = "Fichier d'origine indisponible."; return; }
      if (!window.pdfjsLib) { viewer.textContent = "PDF.js n'est pas chargé sur cette page."; return; }

      let doc;
      try {
        console.log("url: ", url)
        doc = await pdfjsLib.getDocument(url).promise;
        console.log("doc: ", doc)

      } catch (error) {
        if (token === renderToken) viewer.textContent = "PDF illisible.";
        return;
      }
      if (token !== renderToken) { destroyDoc(doc); return; }   // un autre document a été demandé entre-temps
      pdfDoc = doc;
      el(panel, "total-pages").textContent = doc.numPages;

      if (!(await renderAllPages(panel, doc, token))) return;

      panel.querySelector('[data-action="pageDown"]').onclick = () => changePage(panel, -1);
      panel.querySelector('[data-action="pageUp"]').onclick = () => changePage(panel, 1);
      followScroll(panel);
      scrollToPage(panel, Math.min(data.page || 1, doc.numPages));
      window.scrollTo({ top: 0, behavior: "smooth" });
    },

    close(panel) {
      renderToken++;
      release();
      active = null;
      const viewer = el(panel, "viewer");
      viewer.onscroll = null;
      viewer.replaceChildren();
    },
  });
})();
