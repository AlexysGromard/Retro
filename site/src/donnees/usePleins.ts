import { useCallback, useEffect, useState } from 'react'
import { debutDe } from './kilometrage'
import { attendSesPrix, chargerReservoir, completer, type PleinComplet, type Reservoir } from './reservoir'
import type { EtatVehicule } from './types'

const NOUVEL_ESSAI_MS = 10 * 60_000

/**
 * Pleins du mois et `nombre` derniers, du plus récent au plus ancien. Relus quand la jauge, le compteur ou la position
 * change, et tant que leurs prix n'ont pas été téléchargés.
 * Le composant doit être recréé pour une autre voiture.
 */
export function usePleins(vehiculeId: number, { carburantL, kilometrage, position }: EtatVehicule, nombre: number, maintenant: Date) {
  const [lecture, setLecture] = useState<{ reservoir: Reservoir; pleins: PleinComplet[]; enCours: boolean }>()
  const [erreur, setErreur] = useState(false)
  const [essai, setEssai] = useState(0)
  const mois = debutDe(maintenant, 'mois').getTime()
  // La position arrive parfois après la jauge
  const positionLe = position?.transmiseLe?.getTime()

  useEffect(() => {
    const arret = new AbortController()
    let minuteur: number | undefined
    async function charger() {
      try {
        const reservoir = await chargerReservoir(vehiculeId, arret.signal)
        const recents = reservoir.pleins.toReversed().filter((p, i) => i < nombre || p.vuLe.getTime() >= mois)
        if (arret.signal.aborted) return
        // Les pleins déjà affichés restent à l'écran pendant qu'on les relit
        setLecture((avant) => ({ reservoir, pleins: avant?.pleins ?? [], enCours: true }))
        const pleins = await Promise.all(recents.map((p) => completer(vehiculeId, p, reservoir, arret.signal)))
        if (arret.signal.aborted) return
        setLecture({ reservoir, pleins, enCours: false })
        setErreur(false)
        if (pleins.some((p) => attendSesPrix(p, reservoir, new Date()))) minuteur = window.setTimeout(() => setEssai((n) => n + 1), NOUVEL_ESSAI_MS)
      } catch {
        if (!arret.signal.aborted) setErreur(true)
      }
    }
    void charger()
    return () => {
      arret.abort()
      window.clearTimeout(minuteur)
    }
  }, [vehiculeId, carburantL, kilometrage, positionLe, nombre, mois, essai])

  const relire = useCallback(() => setEssai((n) => n + 1), [])
  return { ...lecture, erreur, relire }
}
