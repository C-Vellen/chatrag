// ---------------------------------------------------------
// POPUP DE CONFIRMATION DU SUPPRESSION D'UN DOCUMENT
// ---------------------------------------------------------



const alertBox = document.getElementById("alert-box-doc")
const backButton = alertBox.querySelector("#back-button")

    
function hideAlertBox(e) {
    // masque la boite de confirmation après suppression ou annulation de suppression d'un nouveau contenu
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
    
function deleteDocuments(docsToDelete) {
    // suppression des documents sélectionnés par checkbox + bouton Supprimer
    const alertBox = document.getElementById("alert-box-doc")
    const backButton = alertBox.querySelector("#back-button")
    const shadowMask = document.getElementById("shadow-mask")
    nToDelete = docsToDelete.length
    console.log(nToDelete)
    let msg = null

    if (nToDelete === 1) {
        msg = "Voulez-vous vraiment supprimer le document sélectionné ?"
    } else if (nToDelete > 1) {
        msg = `Voulez-vous vraiment supprimer les ${nToDelete} documents sélectionnés ?`
    } else {
        return;
    }
    const queryString = '?' + docsToDelete.map(item => `doc=${item}`).join('&');
    console.log(queryString)
    alertBox.querySelector("a").href = `/ingest_admin/delete_docs/${queryString}`
    alertBox.querySelector("a").textContent = 'Supprimer'
    alertBox.querySelector("p").textContent = msg
    alertBox.classList.remove("hidden")
    shadowMask.classList.remove("hidden")
    backButton.addEventListener('click', hideAlertBox)
} 
    