import { lazy, Suspense, useState } from 'react'
import type { EtatVehicule, Trajet } from '../donnees/types'
import { duree, heure, ilYa, jourRelatif } from '../format'
import styles from './CartePosition.module.css'
import { Panneau } from './Panneau'

const CarteInteractive = lazy(() => import('./carte/CarteInteractive'))

/** Position actuelle de la voiture (EF-16) et derniers trajets en lignes droites (EF-12, EF-15). */
export function CartePosition({ etat, trajets, maintenant }: { etat: EtatVehicule; trajets: Trajet[]; maintenant: Date }) {
  const [choisi, setChoisi] = useState(trajets[0]?.id)
  const position = etat.position

  return (
    <Panneau titre="Position" precision={`Relevé ${ilYa(etat.releveLe, maintenant)}`} className={styles.panneau}>
      <div className={styles.carte}>
        {position ? (
          <>
            <Suspense>
              <CarteInteractive voiture={position.coordonnees} trajets={trajets} choisi={trajets.find((t) => t.id === choisi)} />
            </Suspense>
            <p className={styles.garee}>Garée depuis {heure(position.transmiseLe)}</p>
          </>
        ) : (
          <p className={styles.vide}>Cette voiture ne transmet pas sa position.</p>
        )}
      </div>

      {position && (
        <p className={styles.transmise}>
          Position transmise par la voiture {jourRelatif(position.transmiseLe, maintenant).toLowerCase()} à {heure(position.transmiseLe)}
        </p>
      )}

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
