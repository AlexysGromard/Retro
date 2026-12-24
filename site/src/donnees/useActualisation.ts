import { useCallback, useEffect, useState } from 'react'

/** Le collecteur relève la voiture toutes les 10 minutes : relire chaque minute suffit */
const INTERVALLE_MS = 60_000
/** Après une erreur, on réessaie plus vite, par exemple le temps que l'API démarre */
const APRES_ERREUR_MS = 10_000
/** Quand on attend une réponse d'un instant à l'autre, par exemple le premier relevé */
const PRESSE_MS = 2_000

interface Lecture<C, T> { cle: C; donnees?: T; erreur?: boolean }

/**
 * Charge des données puis les relit régulièrement tant que la page est visible.
 * Après une erreur, les dernières données lues restent disponibles.
 * `charger` et `presse` doivent être des fonctions stables, définies hors du composant ; une clé `null` suspend la lecture.
 * Tant que `presse` renvoie vrai, les données sont relues toutes les 2 secondes.
 */
export function useActualisation<C extends string | number, T>(
  cle: C | null, charger: (cle: C, signal: AbortSignal) => Promise<T>, presse?: (donnees: T) => boolean,
) {
  const [lecture, setLecture] = useState<Lecture<C, T>>()
  const [essai, setEssai] = useState(0)

  useEffect(() => {
    if (cle === null) return
    const arret = new AbortController()
    let minuteur: ReturnType<typeof setTimeout> | undefined
    let enCours = false

    async function actualiser(cle: C) {
      if (enCours || document.hidden) return
      enCours = true
      clearTimeout(minuteur)
      let delai = INTERVALLE_MS
      try {
        const donnees = await charger(cle, arret.signal)
        if (!arret.signal.aborted) setLecture({ cle, donnees })
        if (presse?.(donnees)) delai = PRESSE_MS
      } catch {
        delai = APRES_ERREUR_MS
        if (!arret.signal.aborted) setLecture((avant) => ({ cle, donnees: avant?.cle === cle ? avant.donnees : undefined, erreur: true }))
      }
      enCours = false
      if (!arret.signal.aborted) minuteur = setTimeout(() => void actualiser(cle), delai)
    }

    const auRetour = () => void actualiser(cle)
    document.addEventListener('visibilitychange', auRetour)
    void actualiser(cle)
    return () => {
      arret.abort()
      clearTimeout(minuteur)
      document.removeEventListener('visibilitychange', auRetour)
    }
  }, [cle, charger, presse, essai])

  const reessayer = useCallback(() => setEssai((n) => n + 1), [])
  // La réponse d'une clé précédente ne doit jamais s'afficher pour la nouvelle (changement de véhicule)
  const actuelle = lecture?.cle === cle ? lecture : undefined
  return { donnees: actuelle?.donnees, erreur: actuelle?.erreur === true, reessayer }
}
