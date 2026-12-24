import { useState } from 'react'
import { expliquer, type Demande } from './acces'

/**
 * Une seule demande à la fois, que l'on peut annuler.
 * Le navigateur n'accepte qu'une fenêtre de passkey par clic : ne jamais en enchaîner deux dans une demande.
 */
export function useDemande() {
  const [essai, setEssai] = useState<{ demande: Demande; arret: AbortController }>()
  const [erreur, setErreur] = useState<string>()

  /** Renvoie faux après un échec, expliqué dans `erreur`, ou une annulation. */
  async function lancer(demande: Demande, agir: (annulation: AbortSignal) => Promise<unknown>): Promise<boolean> {
    const arret = new AbortController()
    setEssai({ demande, arret })
    setErreur(undefined)
    let echec: string | undefined
    try {
      await agir(arret.signal)
    } catch (e) {
      echec = expliquer(e, demande)
    }
    // Une demande annulée ne change plus rien à l'écran : une autre a pu commencer
    if (arret.signal.aborted) return false
    setEssai(undefined)
    setErreur(echec)
    return echec === undefined
  }

  // L'écran redevient libre tout de suite, même si l'appareil ne répond pas à l'annulation
  function annuler() {
    essai?.arret.abort()
    setEssai(undefined)
  }

  return { enCours: essai?.demande, erreur, lancer, annuler }
}
