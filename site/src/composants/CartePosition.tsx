import { lazy, Suspense, useMemo, useState } from 'react'
import type { Fiche } from '../donnees/api'
import { releveAncien } from '../donnees/fraicheur'
import { lirePlage } from '../donnees/plage'
import type { EtatVehicule } from '../donnees/types'
import { useAncre } from '../donnees/useAncre'
import { useTrajets } from '../donnees/useTrajets'
import { ilYa, momentRelatif } from '../format'
import styles from './CartePosition.module.css'
import { Panneau } from './Panneau'
import { Trajets } from './Trajets'

// MapLibre est lourd : la carte se charge à part, après le reste de l'écran (ENF-12).
// Si ce chargement échoue, un message la remplace et le reste de l'écran fonctionne.
const CarteInteractive = lazy(() => import('./carte/CarteInteractive').catch(() => ({ default: CarteIndisponible })))

function CarteIndisponible() {
  return <p className={styles.vide}>La carte n'a pas pu être chargée. Rechargez la page.</p>
}

/** Position de la voiture (EF-16) et trajets de la période choisie, tracés en ligne droite (EF-12). */
export function CartePosition({ vehiculeId, etat, fiche, maintenant, absence }: {
  vehiculeId: number
  etat: EtatVehicule
  fiche: Fiche
  maintenant: Date
  /** Pourquoi il n'y a pas de position, s'il n'y en a pas */
  absence: 'fermee' | 'sans_cle' | 'non_transmise'
}) {
  const ancre = useAncre()
  const plage = useMemo(() => lirePlage(ancre), [ancre])
  const { trajets, complet, erreur, reessayer } = useTrajets(vehiculeId, fiche, plage)
  const [ouvertId, setOuvertId] = useState<{ ancre: string; id: string }>()
  const ouvert = ouvertId?.ancre === ancre ? trajets.find((t) => t.id === ouvertId.id) : undefined
  // Sans période ni choix, le dernier trajet est mis en avant, même s'il vient d'arriver
  const choisi = ouvert ?? (plage ? undefined : trajets[0])
  // Une période se recadre quand elle a fini de charger, ou quand un trajet vient d'arriver
  const vue = !complet && !erreur ? null : plage ? `${ancre} ${trajets[0]?.fin.getTime()}` : 'derniers'
  const { gareeDepuis } = fiche
  const position = etat.position

  let precision: string | undefined
  if (position && gareeDepuis && !releveAncien(etat, maintenant)) precision = `Garée depuis ${momentRelatif(gareeDepuis, maintenant)}`
  else if (position) precision = position.transmiseLe ? `Transmise ${ilYa(position.transmiseLe, maintenant)}` : 'Date inconnue'

  return (
    <Panneau titre="Position" precision={precision}>
      <div className={styles.carte}>
        {position ? (
          <Suspense>
            <CarteInteractive voiture={position.coordonnees} trajets={trajets} choisi={choisi}
              vue={vue} suivre={!plage && choisi === trajets[0]} />
          </Suspense>
        ) : (
          <p className={styles.vide}>
            {absence === 'non_transmise' && 'Aucune position connue pour cette voiture.'}
            {absence === 'sans_cle' && 'Vos positions ne sont pas encore enregistrées.'}
            {absence === 'fermee' && <span>Vos positions sont chiffrées, et ce navigateur ne les a pas encore ouvertes. <a href="#compte">Ouvrir mes positions</a></span>}
          </p>
        )}
      </div>

      {position && (
        <Trajets plage={plage} trajets={trajets} complet={complet} erreur={erreur} onReessayer={reessayer}
          historique={fiche.historique} choisi={choisi} ouvert={ouvert} onOuvrir={(id) => setOuvertId(id ? { ancre, id } : undefined)} maintenant={maintenant} />
      )}
    </Panneau>
  )
}
