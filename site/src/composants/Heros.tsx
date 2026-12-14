import photo from '../assets/voiture.webp'
import type { Commande, EtatVehicule, Vehicule } from '../donnees/types'
import { ilYa, nombre } from '../format'
import styles from './Heros.module.css'

/** Haut de l'écran : choix du véhicule, kilométrage et voiture, animée par les commandes. */
export function Heros({ vehicules, vehicule, etat, maintenant, effet }: {
  vehicules: Vehicule[]
  vehicule: Vehicule
  etat: EtatVehicule
  maintenant: Date
  effet: Commande | null
}) {
  const nuit = effet === 'phares'
  return (
    <section className={styles.heros} aria-label="Voiture">
      <div aria-hidden="true" className={styles.fond} />
      <div aria-hidden="true" className={`${styles.nuit} ${nuit ? styles.nuitActive : ''}`} />

      <div className={styles.scene}>
        <div className={styles.voiture}>
          <div aria-hidden="true" className={styles.reflet} />
          <svg aria-hidden="true" viewBox="30 100 1140 620" className={styles.calque}>
            <defs><filter id="flou" x="-20%" y="-60%" width="140%" height="220%"><feGaussianBlur stdDeviation="11" /></filter></defs>
            <path d="M62 520 L150 545 L470 640 L520 712 L1130 696 L1150 640 L600 560 L150 470Z" fill="#040406" filter="url(#flou)" />
          </svg>
          <img src={photo} alt={`${vehicule.modele}, vue de trois quarts avant`} width={1900} height={1033}
            className={`${styles.photo} ${nuit ? styles.photoNuit : ''}`} />
          {nuit && <AppelDePhares />}
          {effet === 'klaxon' && <Ondes />}
        </div>
      </div>

      <div className={styles.textes}>
        <div className={styles.entete}>
          <p className={styles.marque}>Rétro</p>
          <div role="group" aria-label="Véhicules du compte" className={styles.vehicules}>
            {vehicules.map((v) => (
              <button key={v.id} type="button" disabled={!v.connecte} aria-pressed={v.id === vehicule.id}
                className={v.id === vehicule.id ? styles.vehiculeChoisi : styles.vehicule}>
                {v.connecte ? v.modele : `${v.modele} · non connectée`}
              </button>
            ))}
          </div>
        </div>
        <h1 className={styles.nom}>{vehicule.modele}</h1>
        <p className={styles.kilometrage}>{nombre(etat.kilometrage)} <span>km</span></p>
        <p className={styles.fraicheur}>Relevé {ilYa(etat.releveLe, maintenant)}</p>
      </div>

      <p className={styles.credit}>
        Données d'exemple. Photo modifiée :{' '}
        <a href="https://commons.wikimedia.org/wiki/File:Renault_Clio_VI_IMG_7210.jpg">Alexander Migl</a>,{' '}
        <a href="https://creativecommons.org/licenses/by-sa/4.0">CC BY-SA 4.0</a>
      </p>
    </section>
  )
}

function AppelDePhares() {
  return (
    <svg aria-hidden="true" viewBox="30 100 1140 620" className={`${styles.calque} ${styles.appel}`}>
      <defs>
        <radialGradient id="halo">
          <stop offset="0" stopColor="#ffffff" />
          <stop offset="0.1" stopColor="#fff8ea" stopOpacity="0.85" />
          <stop offset="0.35" stopColor="#ffeccb" stopOpacity="0.24" />
          <stop offset="1" stopColor="#ffeccb" stopOpacity="0" />
        </radialGradient>
        <filter id="lueur" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="7" /></filter>
      </defs>
      <ellipse cx="900" cy="742" rx="430" ry="62" fill="url(#halo)" opacity="0.6" />
      <g fill="none" stroke="#fff3dc" strokeWidth="16" strokeLinecap="round" strokeLinejoin="round" filter="url(#lueur)">
        <path d="M682 556 L738 528M677 575 L713 634 L764 641M1153 530 L1152 622" />
      </g>
      <g fill="none" stroke="#ffffff" strokeWidth="7" strokeLinecap="round" strokeLinejoin="round">
        <path d="M684 555 L736 529M679 576 L714 634 L762 640M1153 534 L1152 618" />
      </g>
      <circle cx="714" cy="461" r="190" fill="url(#halo)" />
      <circle cx="1130" cy="480" r="150" fill="url(#halo)" />
    </svg>
  )
}

function Ondes() {
  return (
    <svg aria-hidden="true" viewBox="30 100 1140 620" className={styles.calque}>
      <g fill="none" stroke="#ffffff" strokeWidth="5">
        {[0, 0.2, 0.4].map((delai) => (
          <circle key={delai} className={styles.onde} cx="1010" cy="570" r="170" style={{ animationDelay: `${delai}s` }} />
        ))}
      </g>
    </svg>
  )
}
