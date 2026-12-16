// Actions clic sur un document :
//    -> affichage de la video, pdf ou txt (view-doc)
// ou -> affichage de la liste des chunks (view-chunks-list)
// ou -> suppression du document (delete-doc)
// ou -> sélection de nouveaux documents pour injection

let lastChecked = null; // Garde en mémoire la dernière case cliquée

const clickReceiver = document.querySelector('[data-click-receiver]')
const listDocuments = document.querySelector("#list-documents")
clickReceiver.addEventListener('click', async (e) => {
    const button = e.target.closest('button')

    if (!button) return
    console.log(button.type)

    if (button.type === "submit") {
        return
    };
    
    if (e.target.type !== 'checkbox') {
        e.preventDefault();
    }
        
    if (button.classList.contains("delete-documents")) {
        console.log("delete button= ", button)
        if (button && !button.disabled) deleteDocuments(button);

    } else if (button.hasAttribute('data-status')) {
        // affichage / masquage des documents selon leur status
        console.log(">>> ", button)
        const statusTarget = button.dataset.status
        console.log(">>> ", statusTarget)
        tbody = document.querySelector("tbody")
        const rows = tbody.querySelectorAll(`tr[data-status="${CSS.escape(statusTarget)}"]`);
        let isHidden = false;
        if (rows.length > 0) {
            isHidden = rows[0].style.display === 'none';
        }
        if (isHidden) {
                // S'ils étaient masqués, on les réaffiche
                rows.forEach(row => row.style.display = '');
                // On remet le bouton à une opacité normale
                button.style.opacity = '1';
                button.style.textDecoration = 'none';
            } else {
                // S'ils étaient visibles, on les masque
                rows.forEach(row => row.style.display = 'none');
                // On grise visuellement le bouton pour indiquer que le statut est masqué
                button.style.opacity = '0.5';
                button.style.textDecoration = 'line-through';
            }

    } else if (button.id === 'check-all') {
        // tout cocher / décocher la liste de nouveaux documents 
        const checkAll = button.querySelector('input');
        // Si on a cliqué sur le bouton autour de l'input, on change son état manuellement :
        if (e.target !== checkAll){
            checkAll.checked = !checkAll.checked
        }
        const checkboxes = document.querySelectorAll('.doc-checkbox input');
        checkboxes.forEach(cb => {
            cb.checked = checkAll.checked;
        });
  
    } else if (button.classList.contains('doc-checkbox')) {
        // sélection multiple de nouveaux documents avec SHIFT
        const checkboxes = Array.from(document.querySelectorAll('.doc-checkbox input'));
        const clickedCheckbox = button.querySelector("input")
        // Si on a cliqué sur le bouton autour de l'input, on change son état manuellement :
        if (e.target !== clickedCheckbox) {
            clickedCheckbox.checked = !clickedCheckbox.checked;
        }
        if (e.shiftKey && lastChecked !== null) {
            const currentIndex = checkboxes.indexOf(clickedCheckbox);
            const lastIndex = checkboxes.indexOf(lastChecked);

            // On détermine le début et la fin de l'intervalle (sélection vers le haut ou le bas)
            const start = Math.min(lastIndex, currentIndex);
            const end = Math.max(lastIndex, currentIndex);

            // On applique l'état de la case actuelle (cochée ou décochée) à tout l'intervalle
            for (let i = start; i <= end; i++) {
                if ( checkboxes[i]) {
                    checkboxes[i].checked = clickedCheckbox.checked;
                }
            }
        }
        // On sauvegarde cette case pour le prochain Shift+clic
        lastChecked = clickedCheckbox;
   
    }
})
