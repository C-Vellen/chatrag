// ---------------------------------------------------------
// POPUP DE CONFIRMATION DU SUPPRESSION D'UN DOCUMENT
// ---------------------------------------------------------



// const alertBox = document.getElementById("alert-box-doc")
// const backButton = alertBox.querySelector("#back-button")
const CHECKED = 'input[name="doc_id"]:checked';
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
    
function hideAlertBox(e) {
    // masque la boite de confirmation après suppression ou annulation de suppression d'un nouveau contenu
    const alertBox = document.getElementById("alert-box")
    const shadowMask = document.getElementById("shadow-mask")

    
    alertBox.classList.add("hidden")
    shadowMask.classList.add("hidden")
}

function deleteDoc(button) {
    // suppression du document par clic sur croix rouge
    const alertBox = document.getElementById("alert-box-doc")
    const backButton = alertBox.querySelector("#back-button")
    const docId = button.getAttribute('data-id')
    const docTitre = button.getAttribute('data-title')
    const shortTitre = docTitre.length > 60 ? docTitre.slice(0, 60) + "..." : docTitre;
    const shadowMask = document.getElementById("shadow-mask")
    alertBox.querySelector("a").href = `/ingest_admin/remove_document/${[docId]}`
    alertBox.querySelector("p").textContent = `Voulez-vous vraiment supprimer le document "${shortTitre}" ?`
    alertBox.classList.remove("hidden")
    shadowMask.classList.remove("hidden")
    backButton.addEventListener('click', hideAlertBox)
} 
function purgeDocuments(docsToPurge) {
    // suppression des documents sélectionnés par checkbox + bouton Supprimer
    const alertBox = document.getElementById("alert-box-doc")
    const backButton = alertBox.querySelector("#back-button")
    const shadowMask = document.getElementById("shadow-mask")
    nToPurge = docsToPurge.length
    console.log(nToPurge)
    let msg = null

    if (nToPurge === 1) {
        msg = "Voulez-vous vraiment purger le document sélectionné ?"
    } else if (nToPurge > 1) {
        msg = `Voulez-vous vraiment purger les ${nToPurge} documents sélectionnés ?`
    } else {
        return;
    }
    const queryString = '?' + docsToPurge.map(item => `doc=${item}`).join('&');
    console.log(queryString)
    alertBox.querySelector("a").href = `/ingest_admin/purge_docs/${queryString}`
    alertBox.querySelector("a").textContent = 'Purger'
    alertBox.querySelector("p").textContent = msg
    alertBox.classList.remove("hidden")
    shadowMask.classList.remove("hidden")
    backButton.addEventListener('click', hideAlertBox)
} 
    
// function deleteDocuments(docsToDelete) {
//     // suppression des documents sélectionnés par checkbox + bouton Supprimer
//     const alertBox = document.getElementById("alert-box-doc")
//     const backButton = alertBox.querySelector("#back-button")
//     const shadowMask = document.getElementById("shadow-mask")
//     nToDelete = docsToDelete.length
//     console.log(nToDelete)
//     let msg = null

//     if (nToDelete === 1) {
//         msg = "Voulez-vous vraiment supprimer le document sélectionné ?"
//     } else if (nToDelete > 1) {
//         msg = `Voulez-vous vraiment supprimer les ${nToDelete} documents sélectionnés ?`
//     } else {
//         return;
//     }
//     const queryString = '?' + docsToDelete.map(item => `doc=${item}`).join('&');
//     console.log(queryString)
//     alertBox.querySelector("a").href = `/ingest_admin/delete_docs/${queryString}`
//     alertBox.querySelector("a").textContent = 'Supprimer'
//     alertBox.querySelector("p").textContent = msg
//     alertBox.classList.remove("hidden")
//     shadowMask.classList.remove("hidden")
//     backButton.addEventListener('click', hideAlertBox)
// } 

function deleteDocuments(button) {
  const ids = Array.from(listDocuments.querySelectorAll(CHECKED)).map((box) => box.value);
  if (ids.length === 0) { say("Aucun document sélectionné.", "warn"); return; }
  button.disabled = true;
  const msg = button.dataset.delMsg

  const alertBox = document.getElementById("alert-box")
  const backButton = alertBox.querySelector("#back-button")
  const actButton = alertBox.querySelector("#act-button")
  const shadowMask = document.getElementById("shadow-mask")

  
  alertBox.querySelector("p").textContent = msg
  backButton.textContent = "Annuler"
  actButton.textContent = "Supprimer"
  alertBox.classList.remove("hidden")
  shadowMask.classList.remove("hidden")
  
  backButton.addEventListener('click', (e) => {
    hideAlertBox(e);
    button.disabled = false;
    })
  console.log("button.dataset.delUrl: ", button.dataset.delUrl)
  actButton.addEventListener('click', async (e) => {
    try {
      const body = new FormData();
      ids.forEach((id) => body.append("doc_id", id));
      console.log(ids)
      const response = await fetch(button.dataset.delUrl, {
          method: "POST", body, credentials: "same-origin", headers: { "X-CSRFToken": csrfToken() },
      });
      if (!response.ok) throw new Error("HTTP " + response.status);
      hideAlertBox()
      window.location.reload()
      return;

    } catch (error) {
      say("La suppression n'a pas abouti: " + error.message, "error");
      button.disabled = false;
      console.log("ERR")

      hideAlertBox()
      return;
    }

  })
    


}
    