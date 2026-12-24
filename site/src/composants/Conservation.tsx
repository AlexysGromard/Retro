import { useState, type FormEvent } from 'react'
import { DUREES, enMois } from '../donnees/acces'
import styles from '../pages/Compte.module.css'
import { Bouton } from './Bouton'
import { Panneau } from './Panneau'

/** Durée de conservation des trajets (ENF-34). La raccourcir efface aussitôt ce qui dépasse. */
export function Conservation({ mois, modifiable, occupe, onChoisir }: {
  mois: number; modifiable: boolean; occupe: boolean; onChoisir: (mois: number) => void
}) {
  const [voulu, setVoulu] = useState<number>()
  const choix = voulu ?? mois
  const plusCourt = choix < mois

  function valider(evenement: FormEvent) {
    evenement.preventDefault()
    onChoisir(choix)
    setVoulu(undefined)
  }

  return (
    <Panneau titre="Durée de conservation" precision={enMois(mois)}>
      <p className={styles.doux}>
        Vos positions et vos trajets sont effacés automatiquement au bout de {enMois(mois)}. Il reste ensuite un kilométrage par
        jour, pour le graphique. <a href="#donnees">Tout savoir sur vos données</a>
      </p>
      {modifiable && (
        <form onSubmit={valider}>
          <fieldset className={styles.durees} disabled={occupe}>
            <legend className={styles.doux}>Garder mes trajets pendant</legend>
            {DUREES.map((duree) => (
              <label key={duree} className={styles.choix}>
                <input type="radio" name="duree" checked={choix === duree} onChange={() => setVoulu(duree)} /> {enMois(duree)}
              </label>
            ))}
          </fieldset>
          <p role="status">
            {plusCourt && <strong>Les trajets de plus de {enMois(choix)} seront effacés tout de suite, sans retour possible.</strong>}
          </p>
          {choix !== mois && (
            <div className={styles.boutons}>
              <Bouton type="submit" disabled={occupe}>{plusCourt ? `Effacer et garder ${enMois(choix)}` : `Garder ${enMois(choix)}`}</Bouton>
              <Bouton discret disabled={occupe} onClick={() => setVoulu(undefined)}>Ne rien changer</Bouton>
            </div>
          )}
        </form>
      )}
    </Panneau>
  )
}
