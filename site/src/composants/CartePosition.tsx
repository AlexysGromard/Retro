import { lazy, Suspense, useMemo, useState } from 'react'
import { releveAncien } from '../donnees/fraicheur'
import type { EtatVehicule, Trajet } from '../donnees/types'
import { distance, duree, heure, heureApproximative, ilYa, jourRelatif, momentRelatif } from '../format'
import styles from './CartePosition.module.css'
import { Panneau } from './Panneau'

// MapLibre est lourd : la carte se charge à part, après le reste de l'écran (ENF-12).
// Si ce chargement échoue, un message la remplace et le reste de l'écran fonctionne.
const CarteInteractive = lazy(() => import('./carte/CarteInteractive').catch(() => ({ default: CarteIndisponible })))

function CarteIndisponible() {
  return <p className={styles.vide}>La carte n'a pas pu être chargée. Rechargez la page.</p>
}

const TRAJETS_AFFICHES = 5

/** Position de la voiture (EF-16) et derniers trajets, tracés en ligne droite (EF-12). */
export function CartePosition({ etat, trajets, gareeDepuis, maintenant, absence }: {
  etat: EtatVehicule
  /** Du plus ancien au plus récent */
  trajets: Trajet[]
  gareeDepuis: Date | null
  maintenant: Date
  /** Pourquoi il n'y a pas de position, s'il n'y en a pas */
  absence: 'fermee' | 'sans_cle' | 'non_transmise'
}) {
  const [choisiId, setChoisiId] = useState<string>()
  const derniers = useMemo(() => trajets.slice(-TRAJETS_AFFICHES).reverse(), [trajets])
  // Sans choix de l'utilisateur, le dernier trajet est mis en avant, même s'il vient d'arriver
  const choisi = derniers.find((t) => t.id === choisiId) ?? derniers[0]
  const position = etat.position

  let precision: string | undefined
  if (position && gareeDepuis && !releveAncien(etat, maintenant)) precision = `Garée depuis ${momentRelatif(gareeDepuis, maintenant)}`
  else if (position) precision = position.transmiseLe ? `Transmise ${ilYa(position.transmiseLe, maintenant)}` : 'Date inconnue'

  return (
    <Panneau titre="Position" precision={precision}>
      <div className={styles.carte}>
        {position ? (
          <Suspense>
            <CarteInteractive voiture={position.coordonnees} trajets={derniers} choisi={choisi} />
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
        <div className={styles.trajets}>
          <h3 className={styles.sousTitre}>Derniers trajets</h3>
          {derniers.length === 0 && (
            <p className={styles.aucun}>Aucun trajet pour l'instant. Le prochain s'affichera ici après l'arrivée de la voiture.</p>
          )}
          <ul className={styles.liste}>
            {derniers.map((t) => (
              <li key={t.id}>
                <button type="button" aria-pressed={t === choisi} className={styles.trajet} onClick={() => setChoisiId(t.id)}>
                  <LigneTrajet trajet={t} maintenant={maintenant} />
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </Panneau>
  )
}

function LigneTrajet({ trajet: t, maintenant }: { trajet: Trajet; maintenant: Date }) {
  const details = [jourRelatif(t.debut, maintenant)]
  // Une durée déduite de la distance n'apprendrait rien
  if (!t.departApproximatif) details.push(duree(t.debut, t.fin))
  if (t.allerRetour) details.push('aller-retour')
  if (t.provisoire) details.push("peut encore s'allonger")
  return (
    <>
      <span aria-hidden="true" className={styles.pastille} />
      <span className={styles.heures}>
        <span>{t.departApproximatif ? heureApproximative(t.debut) : heure(t.debut)} → {heure(t.fin)}</span>
        <span className={styles.detail}>{details.join(' · ')}</span>
        {t.coupure && <span className={styles.alerte}>Des relevés ont manqué : il y a peut-être eu plusieurs trajets.</span>}
      </span>
      <span className={styles.distance}>{distance(t.distanceKm)}</span>
    </>
  )
}
