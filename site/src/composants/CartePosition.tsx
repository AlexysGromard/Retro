import { lazy, Suspense, useState } from 'react'
import type { EtatVehicule, Trajet } from '../donnees/types'
import { duree, heure, ilYa, jourRelatif, momentRelatif } from '../format'
import styles from './CartePosition.module.css'
import { Panneau } from './Panneau'

// MapLibre est lourd : la carte se charge à part, après le reste de l'écran (ENF-12).
// Si ce chargement échoue, un message la remplace et le reste de l'écran fonctionne.
const CarteInteractive = lazy(() => import('./carte/CarteInteractive').catch(() => ({ default: CarteIndisponible })))

function CarteIndisponible() {
  return <p className={styles.vide}>La carte n'a pas pu être chargée. Rechargez la page.</p>
}

/** Position de la voiture (EF-16) et derniers trajets, tracés en ligne droite (EF-12, EF-15). */
export function CartePosition({ etat, trajets, maintenant }: { etat: EtatVehicule; trajets: Trajet[]; maintenant: Date }) {
  const [choisi, setChoisi] = useState(trajets[0]?.id)
  const position = etat.position

  return (
    <Panneau titre="Position" precision={position && `Transmise ${ilYa(position.transmiseLe, maintenant)}`}>
      <div className={styles.carte}>
        {position ? (
          <>
            <Suspense>
              <CarteInteractive voiture={position.coordonnees} trajets={trajets} choisi={trajets.find((t) => t.id === choisi)} />
            </Suspense>
            <p className={styles.garee}>Garée depuis {momentRelatif(position.transmiseLe, maintenant)}</p>
          </>
        ) : (
          <p className={styles.vide}>Cette voiture ne transmet pas sa position.</p>
        )}
      </div>

      {trajets.length > 0 && (
        <div className={styles.trajets}>
          <h3 className={styles.sousTitre}>Derniers trajets</h3>
          <ul className={styles.liste}>
            {trajets.map((t) => (
              <li key={t.id}>
                <button type="button" aria-pressed={t.id === choisi} className={styles.trajet} onClick={() => setChoisi(t.id)}>
                  <span aria-hidden="true" className={styles.pastille} />
                  <span className={styles.heures}>
                    <span>{heure(t.debut)} → {heure(t.fin)}</span>
                    <span className={styles.detail}>{jourRelatif(t.debut, maintenant)} · {duree(t.debut, t.fin)}</span>
                  </span>
                  <span className={styles.distance}>{t.distanceKm} km</span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </Panneau>
  )
}
