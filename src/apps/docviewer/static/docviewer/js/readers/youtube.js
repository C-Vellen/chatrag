/*
 * docviewer/static/docviewer/readers/youtube.js
 * Vidéo entière (document) ou extrait (chunk : data.start / data.end en secondes).
 * Vignette d'abord ; la vidéo démarre au clic, avec l'API IFrame de YouTube (chargée si besoin).
 * Données lues : title, thumbnail, thumbnail_fallback, video_id, start, end, duration.
 */
(function () {
  "use strict";

  let player = null;       // lecteur YT.Player en cours
  let endTimer = null;     // pause automatique à la fin d'un extrait
  let playToken = 0;       // invalide un démarrage devenu obsolète (fermeture, autre document)

  const el = (panel, name) => panel.querySelector('[data-element="' + name + '"]');
  const show = (element, visible) => DocViewer.show(element, visible);

  function formatTime(seconds) {
    const total = Math.max(0, Math.floor(seconds));
    const h = Math.floor(total / 3600);
    const m = Math.floor((total % 3600) / 60);
    const s = total % 60;
    const pad = (n) => String(n).padStart(2, "0");
    return (h ? h + ":" : "") + pad(m) + ":" + pad(s);
  }

  function truncate(text, maxLength) {
    if (!text) return "";
    return text.length > maxLength ? text.slice(0, maxLength) + "..." : text;
  }

  // Charge l'API IFrame si la page ne l'a pas déjà fait, puis attend qu'elle soit prête.
  function loadApi() {
    return new Promise((resolve, reject) => {
      if (!window.YT && !document.querySelector('script[src*="youtube.com/iframe_api"]')) {
        const tag = document.createElement("script");
        tag.src = "https://www.youtube.com/iframe_api";
        document.head.append(tag);
      }
      const started = Date.now();
      (function wait() {
        if (window.YT && window.YT.Player) return resolve();
        if (Date.now() - started > 10000) return reject(new Error("API YouTube indisponible"));
        setTimeout(wait, 100);
      })();
    });
  }

  function destroyPlayer() {
    clearTimeout(endTimer);
    if (player) {
      try { player.destroy(); } catch (e) { /* déjà détruit */ }
      player = null;
    }
  }

  function schedulePause(seconds) {
    clearTimeout(endTimer);
    endTimer = setTimeout(() => {
      if (player && player.pauseVideo) player.pauseVideo();
    }, seconds * 1000);
  }

  async function startPlayer(panel, data) {
    if (!/^[A-Za-z0-9_-]{11}$/.test(data.video_id || "")) return;
    const token = ++playToken;
    show(el(panel, "thumbnail-frame"), false);
    const holder = el(panel, "player-iframe");
    show(holder, true);

    try {
      await loadApi();
    } catch (error) {
      if (token === playToken) holder.textContent = "Lecteur YouTube indisponible.";
      return;
    }
    if (token !== playToken) return;           // fermé ou remplacé pendant le chargement

    destroyPlayer();
    // YT.Player remplace son élément cible : on en recrée un à chaque lecture (ratio 16:9 fixé par le conteneur).
    const target = document.createElement("div");
    target.dataset.element = "yt-player";
    target.style.cssText = "position:absolute; top:0; left:0; width:100%; height:100%;";
    holder.replaceChildren(target);

    const start = Number(data.start || 0);
    console.log("start-video", start)
    const end = data.end ? Number(data.end): null ;
    player = new YT.Player(target, {
      width: "100%",
      height: "100%",
      videoId: data.video_id,
      playerVars: { autoplay: 1, start: Math.floor(start), rel: 0, modestbranding: 1 },
      events: {
        onReady(event) {
          event.target.playVideo();
          if (end) schedulePause(end - start);
        },
        onStateChange(event) {
          // Relance le décompte si l'utilisateur repart en arrière dans l'extrait
          if (end && event.data === YT.PlayerState.PLAYING) {
            clearTimeout(endTimer);
            const remaining = end - Math.floor(event.target.getCurrentTime());
            if (remaining > 0) schedulePause(remaining);
          }
        },
      },
    });
  }

  DocViewer.register("youtube", {
    open(panel, data) {
      playToken++;
      destroyPlayer();
      el(panel, "player-iframe").replaceChildren();
      show(el(panel, "player-iframe"), false);
      console.log("Titre:", data.title)
      el(panel, "title").textContent = data.title;
      el(panel, "timestamp").textContent = data.end != null
        ? formatTime(data.start || 0) + " → " + formatTime(data.end)
        : (data.duration ? "durée: " + formatTime(data.duration) : "");

      const img = el(panel, "thumbnail");
      img.onerror = () => {
        img.onerror = null;                    // une seule tentative : maxresdefault -> hqdefault
        if (data.thumbnail_fallback) img.src = data.thumbnail_fallback;
      };
      img.src = data.thumbnail || data.thumbnail_fallback || "";
      show(el(panel, "thumbnail-frame"), true);

      panel.querySelector('[data-action="play"]').onclick = () => startPlayer(panel, data);
      window.scrollTo({ top: 0, behavior: "smooth" });
    },

    close(panel) {
      playToken++;
      destroyPlayer();
      el(panel, "player-iframe").replaceChildren();
      show(el(panel, "player-iframe"), false);
      show(el(panel, "thumbnail-frame"), false);
      el(panel, "title").textContent = "";
      el(panel, "timestamp").textContent = "";
    },
  });
})();
