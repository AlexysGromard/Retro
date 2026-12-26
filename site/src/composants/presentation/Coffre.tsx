import { useVue } from '../../donnees/useVue'
import styles from './Coffre.module.css'

const POSITION = '45,7640  4,8357'

/** Le chemin d'une position : lisible au départ et à l'arrivée, chiffrée entre les deux. */
export function Coffre() {
  const { element, vue } = useVue<HTMLOListElement>()
  return (
    <ol ref={element} data-vue={vue} className={styles.chemin}>
      <li>
        <h3>La voiture se gare</h3>
        <p className={styles.valeur}>{POSITION}</p>
        <p>Renault transmet sa position à Rétro.</p>
      </li>
      <li className={styles.ferme}>
        <h3>Rétro la chiffre aussitôt</h3>
        <p className={styles.valeur}><span aria-hidden="true" className={styles.clair}>{POSITION}</span><span className={styles.chiffre}>BHx9qT4vLm2Zc7R…</span></p>
        <p>Il ne garde que cette version de la position, et ne peut pas l'ouvrir.</p>
      </li>
      <li className={styles.ouvre}>
        <h3>Votre appareil l'ouvre</h3>
        <p className={styles.valeur}><span aria-hidden="true" className={styles.chiffre}>BHx9qT4vLm2Zc7R…</span><span className={styles.clair}>{POSITION}</span></p>
        <p>Votre empreinte ou votre visage débloque la clé, dans votre navigateur.</p>
      </li>
    </ol>
  )
}
