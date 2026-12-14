import type { Commande } from '../donnees/types'
import styles from './Silhouette.module.css'

// Profil d'une Clio, une unité par centimètre : 4,05 m de long, 1,44 m de haut, 2,58 m d'empattement.
// La voiture regarde vers la droite et ses roues touchent le sol en y = 150.
const SOL = 150
const PHARE = { x: 402, y: 78 }

/** Ombre d'une citadine, posée sur l'horizon. Les phares clignotent et des ondes partent de l'avant après une commande. */
export function Silhouette({ effet, className }: { effet: Commande | null; className?: string }) {
  return (
    <svg aria-hidden="true" viewBox="0 0 420 160" className={`${styles.silhouette} ${className ?? ''}`}>
      <defs>
        <linearGradient id="sol" gradientUnits="userSpaceOnUse" x1="0" y1={SOL - 2} x2="0" y2={SOL + 10}>
          <stop offset="0" stopColor="#08080b" stopOpacity="0.6" />
          <stop offset="1" stopColor="#08080b" />
        </linearGradient>
        <radialGradient id="ombre">
          <stop offset="0" stopColor="#000000" stopOpacity="0.7" />
          <stop offset="1" stopColor="#000000" stopOpacity="0" />
        </radialGradient>
        <radialGradient id="halo">
          <stop offset="0" stopColor="#ffffff" />
          <stop offset="0.15" stopColor="#fff6e5" stopOpacity="0.8" />
          <stop offset="1" stopColor="#ffeccb" stopOpacity="0" />
        </radialGradient>
        <filter id="flou" x="-10%" y="-20%" width="120%" height="140%">
          <feGaussianBlur stdDeviation="3" />
        </filter>
        <linearGradient id="faisceau" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0" stopColor="#fff6e5" stopOpacity="0.7" />
          <stop offset="1" stopColor="#fff6e5" stopOpacity="0" />
        </linearGradient>
      </defs>

      {/* Le sol couvre toute la largeur de l'écran ; la section qui contient la silhouette coupe ce qui dépasse */}
      <rect x="-4000" y={SOL - 2} width="8000" height="2000" fill="url(#sol)" />
      <ellipse cx="210" cy={SOL} rx="210" ry="7" fill="url(#ombre)" />

      {/* Ombre floue de la voiture : carrosserie et roues, avec les vitres découpées pour laisser passer la lumière */}
      <g className={styles.ombre} filter="url(#flou)">
        <path
          fillRule="evenodd"
          d="M28 130C18 130 14 125 14 116L13 96C13 84 15 70 18 60C19 56 20 54 22 51L40 23C42 20 46 18 52 17C100 10 160 6 205 6C222 6 236 9 248 16L300 50C340 54 372 59 394 66C404 70 410 78 411 88L412 108C412 120 409 128 400 130H365A37 37 0 1 0 295 130H107A37 37 0 1 0 37 130Z
            M289 53L240 19C236 15 231 13 224 12.5L190 12V50.4Z
            M182 50.2V12C150 12.2 115 14 88 19C74 22 64 30 56 40C53 44 56 47 60 47Z"
        />
        <circle cx="72" cy="118" r="32" />
        <circle cx="330" cy="118" r="32" />
      </g>

      {effet === 'phares' && (
        <g className={styles.appel}>
          <path d={`M${PHARE.x} ${PHARE.y - 5}L570 ${PHARE.y - 30}V${PHARE.y + 40}L${PHARE.x} ${PHARE.y + 5}Z`} fill="url(#faisceau)" />
          <circle cx={PHARE.x} cy={PHARE.y} r="44" fill="url(#halo)" />
        </g>
      )}
      {effet === 'klaxon' && (
        <g fill="none" stroke="#ffffff" strokeWidth="2.5">
          {[0, 0.2, 0.4].map((delai) => (
            <circle key={delai} className={styles.onde} cx={PHARE.x} cy={PHARE.y} r="60" style={{ animationDelay: `${delai}s` }} />
          ))}
        </g>
      )}
    </svg>
  )
}
