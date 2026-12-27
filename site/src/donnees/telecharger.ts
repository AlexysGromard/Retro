import { appareil, installee } from './installation'

/** Propose un fichier créé dans cette page. À appeler pendant un clic. */
export function telecharger(contenu: Blob, nom: string) {
  // Une application de l'iPhone ouvrirait le fichier à sa place, sans moyen de revenir : proposer plutôt de l'enregistrer ou de l'imprimer
  if (installee() && appareil() === 'iphone') {
    const fichiers = { files: [new File([contenu], nom, { type: contenu.type })] }
    if (navigator.canShare?.(fichiers)) {
      navigator.share(fichiers).catch((erreur: unknown) => {
        // La personne a refermé la fenêtre
        if (!(erreur instanceof DOMException && erreur.name === 'AbortError')) enregistrer(contenu, nom)
      })
      return
    }
  }
  enregistrer(contenu, nom)
}

function enregistrer(contenu: Blob, nom: string) {
  const adresse = URL.createObjectURL(contenu)
  const lien = document.createElement('a')
  lien.href = adresse
  lien.download = nom
  lien.click()
  setTimeout(() => URL.revokeObjectURL(adresse), 60_000)
}
