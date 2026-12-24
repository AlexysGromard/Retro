import { useCallback, useEffect, useMemo, useState } from 'react'
import { chargerAnciens, type Fiche } from './api'
import { minuit } from './kilometrage'
import { dePlage, type Plage } from './plage'
import type { Trajet } from './types'

const DERNIERS = 5
const AUCUN: Trajet[] = []

interface Lecture { cle: string; trajets: Trajet[]; fini?: boolean; erreur?: boolean }

/** Trajets anciens, lus une seule fois par lots. Des dates vides (`debut >= fin`) ne lisent rien. */
function useAnciens(vehiculeId: number, debut: number, fin: number) {
  const [lecture, setLecture] = useState<Lecture>()
  const [essai, setEssai] = useState(0)
  const cle = `${vehiculeId} ${debut} ${fin} ${essai}`
  const utile = debut < fin

  useEffect(() => {
    if (!utile) return
    const arret = new AbortController()
    async function charger() {
      let trajets = AUCUN
      try {
        for await (trajets of chargerAnciens(vehiculeId, new Date(debut), new Date(fin), arret.signal)) {
          if (arret.signal.aborted) return
          setLecture({ cle, trajets })
        }
        setLecture({ cle, trajets, fini: true })
      } catch {
        if (!arret.signal.aborted) setLecture({ cle, trajets, erreur: true })
      }
    }
    void charger()
    return () => arret.abort()
  }, [utile, vehiculeId, debut, fin, cle])

  const reessayer = useCallback(() => setEssai((n) => n + 1), [])
  // Les trajets d'une autre période ou d'une autre voiture ne doivent jamais s'afficher
  const actuelle = utile && lecture?.cle === cle ? lecture : undefined
  return { trajets: actuelle?.trajets ?? AUCUN, complet: !utile || actuelle?.fini === true, erreur: actuelle?.erreur === true, reessayer }
}

/** Trajets de la période, ou les derniers sans période, du plus récent au plus ancien. */
export function useTrajets(vehiculeId: number, fiche: Fiche, plage: Plage | null) {
  const { trajets: recents, trajetsDepuis, historique } = fiche
  // Inutile de chercher avant le premier relevé
  const debut = plage ? Math.max(plage.debut.getTime(), historique[0]?.jour.getTime() ?? Infinity) : 0
  const fin = plage ? Math.min(minuit(plage.fin, 1).getTime(), trajetsDepuis.getTime()) : 0
  const { trajets: anciens, ...etat } = useAnciens(vehiculeId, debut, fin)
  const trajets = useMemo(() => (plage
    ? [...anciens, ...recents.filter((t) => t.fin >= trajetsDepuis && dePlage(t, plage))]
    : recents.slice(-DERNIERS)).reverse(), [plage, anciens, recents, trajetsDepuis])
  return { trajets, ...etat }
}
