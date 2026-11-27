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
  const element = document.querySelector('[data-element="progress-message"]');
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
 
function deleteDocuments(button) {
  const ids = Array.from(listDocuments.querySelectorAll(CHECKED)).map((box) => box.value);
  if (ids.length === 0) { say("Aucun document sélectionné.", "warn"); return; }
  button.disabled = true;
  const msg = button.dataset.delMsg

  const alertBox = document.getElementById("alert-box")
  const backButton = alertBox.querySelector("#back-button")
  const actButton = alertBox.querySelector("#act-button")
  const shadowMask = document.getElementById("shadow-mask")
  
  alertBox.querySelector("p").textContent = "Voulez-vous supprimer " + msg + " documents sélectionnés ?"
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
      listDocuments.querySelectorAll(CHECKED).forEach((box) => {box.checked=false})
      const checkAll = document.querySelector('#check-all input[type="checkbox"]');
      if (checkAll) {
        checkAll.checked = false;
      }
      window.location.reload()
      return;

    } catch (error) {
      // say("La suppression n'a pas abouti: " + error.message, "error");
      button.disabled = false;
      console.log("ERR")

      hideAlertBox()
      return;
    }

  })
    


}
    