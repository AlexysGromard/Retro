import { appareil, installee } from './installation'

/** Propose un fichier créé dans cette page. À appeler pendant un clic. Renvoie faux si l'appareil a refusé. */
export async function telecharger(contenu: Blob, nom: string): Promise<boolean> {
  if (!installee() || appareil() !== 'iphone') {
    enregistrer(contenu, nom)
    return true
  }
  // Une application de l'iPhone ouvrirait le fichier à sa place, sans moyen de revenir, et les codes de récupération ne se
  // montrent qu'une fois : proposer de l'enregistrer ou de l'imprimer, et ne jamais quitter la page
  try {
    await navigator.share({ files: [new File([contenu], nom, { type: contenu.type })] })
    return true
  } catch (erreur) {
    // La personne a refermé la fenêtre, ou touché deux fois le bouton : la première est encore ouverte
    return erreur instanceof DOMException && ['AbortError', 'InvalidStateError'].includes(erreur.name)
  }
}

function enregistrer(contenu: Blob, nom: string) {
  const adresse = URL.createObjectURL(contenu)
  const lien = document.createElement('a')
  lien.href = adresse
  lien.download = nom
  lien.click()
  setTimeout(() => URL.revokeObjectURL(adresse), 60_000)
}
