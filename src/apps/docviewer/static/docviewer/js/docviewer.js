/*
 * docviewer/static/docviewer/docviewer.js  -  noyau commun (tableau de bord et chat)
 *
 * Trois tâches :
 *   1. écouter les clics sur `.view-doc` ;
 *   2. lire le JSON `data-viewer-data` (sur le bouton, ou sur la ligne `.headline-title` qui le contient) ;
 *   3. confier l'affichage au lecteur enregistré sous `data.viewer` (readers/*.js).
 * Et ce qui est commun à tous les types, pour ne pas le recopier dans chaque lecteur :
 *   fermer le lecteur précédent, surligner la ligne de la liste, émettre docviewer:open / docviewer:close.
 *
 * Contrat d'un lecteur :  DocViewer.register("clé", {
 *   open(panel, data)   affiche le document dans son panneau ([data-reader="clé"]) ; peut être async
 *   close(panel)        facultatif : libère (arrête la vidéo, annule un chargement...)
 * })
 * Outils offerts aux lecteurs : DocViewer.show(element, visible), DocViewer.safeUrl(url).
 */
(function () {
  "use strict";

  // --- À adapter à ta page ----------------------------------------------------------
  const ROW_SELECTOR = ".headline-title";        // ligne de la liste qui contient le bouton
  const ROW_ACTIVE_CLASS = "bg-focuscolor-line"; // classe de la ligne du document affiché
  // const ROW_ACTIVE_CLASS = "bg-yellow-500"; // classe de la ligne du document affiché
  // ------------------------------------------------------------------------------------

  const readers = {};
  let current = null;                            // un seul lecteur ouvert à la fois : { zone, panel, reader }

  const all = (root, selector) => Array.from(root.querySelectorAll(selector));
  const findZone = (id) => all(document, "[data-viewer-zone]").find((z) => z.dataset.viewerZone === id) || null;
  
  const viewerSelectors = [
    ".view-doc",
    ".view-script",
    ".view-chunks-list",
    ".view-chunk",
    ".view-indexed-doc",
  ];

  const chunksList = document.getElementById('chunks-viewer')

  // `hidden` (attribut) ET la classe Tailwind `hidden` : le masquage tient quelle que soit la feuille de style.
  function show(element, visible) {
    element.hidden = !visible;
    element.classList.toggle("hidden", !visible);
    console.log("element= ", element)
  }

  // N'accepte qu'une URL du site ou en http(s) : jamais javascript: ni data:
  function safeUrl(url) {
    if (!url) return "";
    try {
      const protocol = new URL(url, window.location.href).protocol;
      return protocol === "http:" || protocol === "https:" ? url : "";
    } catch (e) {
      return "";
    }
  }

  const clearRows = () => all(document, ROW_SELECTOR).forEach((row) => row.classList.remove(ROW_ACTIVE_CLASS));

  function teardown() {
    if (!current) return null;
    const { zone, panel, reader } = current;
    current = null;
    if (reader.close) reader.close(panel);
    show(zone, false);
    clearRows();
    return zone;
  }

  const DocViewer = {
    register(key, reader) { readers[key] = reader; },
    show,
    safeUrl,

    open_docreader(typeViewer, zone, data, row) {
      teardown();
      closer("script-viewer")
      closer("chunks-viewer")
      console.log("data.viewer= ", data.viewer)
      const key = readers[data.viewer] ? data.viewer : "default";
      const reader = readers[key];
      const panels = all(zone, "[data-reader]");
      const panel = panels.find((p) => p.dataset.reader === key) || panels.find((p) => p.dataset.reader === "default");
      console.log("panel, key= ", panel, key)
      // Jamais d'échec silencieux : tout manque se lit dans la console.
      if (!reader) {
        console.warn("DocViewer : aucun lecteur enregistré pour", data.viewer, "(readers/*.js chargés après docviewer.js ?)");
        return;
      }
      if (!panel) {
        console.warn('DocViewer : aucun panneau [data-reader="' + key + '"] dans la zone', zone,
          "(gabarits docviewer/readers/*.html à jour ? chaque panneau doit porter data-reader)");
        return;
      }
      panels.forEach((p) => show(p, p === panel));
      show(zone, true);
      if (row) row.classList.add(ROW_ACTIVE_CLASS);
      current = { zone, panel, reader };

      const fail = (error) => console.error("DocViewer : le lecteur", key, "a échoué :", error);
      try { Promise.resolve(reader.open(panel, data)).catch(fail); } catch (error) { fail(error); }
      document.dispatchEvent(new CustomEvent("docviewer:open", { detail: { data, zone } }));
    },

    close() {
      const zone = teardown();
      if (zone) document.dispatchEvent(new CustomEvent("docviewer:close", { detail: { zone } }));
    },
  };

  const scriptviewer = async (btn) => {
    const docScriptStatus = btn.getAttribute('data-script-status')
    const baseUrl = btn.getAttribute('data-url');
    const scriptView = document.getElementById("script-viewer")

    if (docScriptStatus === 'NONE') {
        scriptView.innerHTML = "<p style='color:gray;'>Pas de script.</p>";
        scriptView.classList.remove('hidden');
    } else if (docScriptStatus === 'WIP') {
        scriptView.innerHTML = "<p style='color:emarald;'>Script en cours de chargement.</p>";
        scriptView.classList.remove('hidden');
    } else if (docScriptStatus === 'ERR') {
        scriptView.innerHTML = "<p style='color:red;'>Erreur sur le script.</p>";
        scriptView.classList.remove('hidden');
    } else if (docScriptStatus === 'READY') {
      document.querySelectorAll('.headline-title').forEach(d => d.classList.remove('bg-focuscolor-line')); 
      btn.closest('.headline-title').classList.add('bg-focuscolor-line');
      closer("chunks-viewer")
      DocViewer.close();
      try {
          // appel URL de la vue Django fournie par ingest_admin.views.read_script
          const response = await fetch(baseUrl);
          
          if (!response.ok) throw new Error("Erreur lors du chargement du script");
          // récupération du contenu et injection dans le conteneur chunkList
          const scriptContent = await response.text();
          scriptView.innerHTML = scriptContent
          scriptView.classList.remove('hidden');
      } catch (error) {
          console.error(error);
          scriptView.innerHTML = "<p style='color:red;'>Impossible de charger le script.</p>";
          scriptView.classList.remove('hidden');
      }
  }}

  const chunkviewer = async (btn) => {
    const baseUrl = btn.getAttribute('data-url');
    const chunkIndex = btn.getAttribute('data-index');
    const chunksUrl = `${baseUrl}?chunk=${chunkIndex}`
    const chunksList = document.getElementById("chunks-viewer")


    document.querySelectorAll('.headline-title').forEach(d => d.classList.remove('bg-focuscolor-line')); 
    btn.closest('.headline-title').classList.add('bg-focuscolor-line');
    closer("script-viewer")
    DocViewer.close();
    try {
        // appel URL de la vue Django fournie par ingest_admin.views.read_chunks
        const response = await fetch(chunksUrl);
        
        if (!response.ok) throw new Error("Erreur lors du chargement des chunks");
        // récupération du contenu et injection dans le conteneur chunkList
        const chunksListContent = await response.text();
        chunksList.innerHTML = chunksListContent
        chunksList.classList.remove('hidden');
    } catch (error) {
        console.error(error);
        chunksList.innerHTML = "<p style='color:red;'>Impossible de charger les chunks.</p>";
        chunksList.classList.remove('hidden');
    }
  }

  const closer = (viewerId) => {
    console.log(viewerId)
    const viewer = document.getElementById(viewerId)
    if (viewer) {
      viewer.classList.add('hidden')
      viewer.innerHTML = ''
      console.log("CHUNK CLOSER in chunkcloser")
      clearRows();
      // document.querySelectorAll('.headline-title').forEach(d => d.classList.remove('bg-focuscolor-line'));
    }
    
  }


  document.addEventListener("click", async (event) => {
    if (event.target.closest('[data-action="close-viewer"]')) {
      console.log("CHUNK CLOSER in addEventListener")
      closer("script-viewer")
      closer("chunks-viewer")
      DocViewer.close();
      return;
    }
    
    const button = event.target.closest(viewerSelectors.join(", "));
    if (!button) return;

    
    // |||||||||||||||||||||||||||||||||||||||||||||
    if (button.classList.contains("view-script")) {
      await scriptviewer(button);
      return;
    }
    if (button.classList.contains("view-chunks-list")) {
      await chunkviewer(button);
      return;
    }
    // |||||||||||||||||||||||||||||||||||||||||||||


    // type d'affichage (doc, doc indexé, script, chunks list, chunk)
    const viewerClasses = viewerSelectors.map((sel) => sel.slice(1));
    const typeViewer = viewerClasses.find((cls) => button.classList.contains(cls)) || null;
    if (!typeViewer) return;

    // paramètres d'affichage (url, index, timestamp, pages,...)
    const holder = button.closest("[data-viewer-data]");       // le bouton lui-même, ou la ligne qui le contient
    if (!holder) return;
    let data;
    console.log("holder: ", holder) //test
    try {
      data = JSON.parse(holder.dataset.viewerData);
    } catch (e) {
      return;                                                  // attribut illisible : on ignore
    }
    // zone d'affichage 
    const zoneHolder = button.closest("[data-zone]");        // chat : zone sous le message ; sinon "main"
    const id = zoneHolder.dataset.zone ? zoneHolder.dataset.zone : "main";
    const zone = findZone(id);
    console.log("typeViewer= ", typeViewer)
    console.log("data= ", data)
    console.log("id de la zone d'affichage= ", id)
    console.log("zone= ", zone)
    if (!zone) {
      console.warn("DocViewer : aucune zone [data-viewer-zone=\"" + id + "\"] (include docviewer/document_viewer.html ?)");
      return;
    }
    DocViewer.open_docreader(typeViewer, zone, data, button.closest(ROW_SELECTOR));
  });

  // Lecteur de repli : type sans lecteur dédié.
  DocViewer.register("default", {
    open_docreader(panel, data) {
      const url = safeUrl(data.url);
      const link = panel.querySelector('[data-element="link"]');
      const message = panel.querySelector('[data-element="message"]');
      if (link) { link.href = url || "#"; link.hidden = !url; }
      if (message) message.hidden = Boolean(url);
    },
  });

  window.DocViewer = DocViewer;
})();
