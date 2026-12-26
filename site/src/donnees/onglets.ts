// Une déconnexion dans un onglet doit aussi effacer les trajets affichés dans les autres.

// Un seul canal par page : elle ne reçoit pas ses propres messages
const canal = new BroadcastChannel('retro-session')

/** À appeler dès que la session est fermée, ou remplacée par celle d'un autre compte. */
export const annoncerDepart = () => canal.postMessage('depart')

/** `partir` est appelé quand un autre onglet a fermé ou remplacé la session. Renvoie de quoi ne plus écouter. */
export function ecouterDepart(partir: () => void): () => void {
  // Le bouton « Précédent » peut ressortir une page telle qu'elle était, sans qu'elle ait reçu le message
  const auRetour = (evenement: PageTransitionEvent) => { if (evenement.persisted) partir() }
  canal.addEventListener('message', partir)
  addEventListener('pageshow', auRetour)
  return () => {
    canal.removeEventListener('message', partir)
    removeEventListener('pageshow', auRetour)
  }
}
