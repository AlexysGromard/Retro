/** Propose un fichier créé dans cette page. */
export function telecharger(contenu: Blob, nom: string) {
  const adresse = URL.createObjectURL(contenu)
  const lien = document.createElement('a')
  lien.href = adresse
  lien.download = nom
  lien.click()
  setTimeout(() => URL.revokeObjectURL(adresse), 60_000)
}
