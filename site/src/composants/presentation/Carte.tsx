import { useVue } from '../../donnees/useVue'
import styles from './Carte.module.css'

// Une ville qui n'existe pas. Comme dans Rétro, une ligne droite relie le départ et l'arrivée.
const RUES = [
  'M-20 96C180 120 300 60 470 92S820 150 1240 60', 'M-20 236C160 222 330 262 520 236S900 190 1240 250', 'M-20 410C200 380 380 430 620 396S980 420 1240 372',
  'M110-20C96 140 160 300 132 560', 'M300-20C330 120 280 330 322 560', 'M520-20C500 160 560 330 528 560', 'M730-20C764 170 716 340 752 560', 'M960-20C930 150 990 360 958 560',
]
const RUELLES = [
  'M-20 160L420 176 620 150', 'M200-20L236 560', 'M410-20L424 560', 'M-20 320L300 312 700 336', 'M620 96L650 560', 'M840 40L860 560', 'M560 300L1240 312',
  'M60 60L330 470', 'M640 470L1100 90', 'M1080-20L1096 560', 'M-20 490L540 470 1240 500', 'M700 150L1240 170', 'M330 20L820 30',
]
const LIEUX = { maison: [252, 392], travail: [588, 138], courses: [430, 300] } as const
const TRAJETS = [
  { de: LIEUX.maison, a: LIEUX.travail, heures: '08:12 → 08:34', duree: '22 min', km: '12 km' },
  { de: LIEUX.travail, a: LIEUX.courses, heures: '17:46 → 18:01', duree: '15 min', km: '7 km' },
  { de: LIEUX.courses, a: LIEUX.maison, heures: '18:40 → 18:52', duree: '12 min', km: '5 km' },
]

/** La journée d'une voiture : chaque trajet se trace, puis s'ajoute à la liste. */
export function Carte() {
  const { element, vue } = useVue<HTMLDivElement>()
  return (
    <div ref={element} data-vue={vue} className={styles.scene}>
      <svg aria-hidden="true" viewBox="0 0 1200 540" preserveAspectRatio="xMinYMid slice" className={styles.plan}>
        <path className={styles.fleuve} d="M-20 300C120 280 200 180 330 200S500 420 700 430 1000 260 1240 330" />
        <g className={styles.ruelles}>{RUELLES.map((d) => <path key={d} d={d} />)}</g>
        <g className={styles.rues}>{RUES.map((d) => <path key={d} d={d} />)}</g>
        {TRAJETS.map(({ de, a, heures }, i) => (
          <path key={heures} pathLength={1} className={styles.trajet} style={{ animationDelay: `${0.3 + i * 1.1}s` }} d={`M${de.join(' ')}L${a.join(' ')}`} />
        ))}
        {Object.values(LIEUX).map(([x, y]) => <circle key={x} cx={x} cy={y} r="9" className={styles.lieu} />)}
        <circle cx={LIEUX.maison[0]} cy={LIEUX.maison[1]} r="12" className={styles.voiture} />
      </svg>
      <div className={styles.journee}>
        <p className={styles.total}>24 km <span>dans la journée</span></p>
        <ul>
          {TRAJETS.map(({ heures, duree, km }, i) => (
            <li key={heures} style={{ animationDelay: `${1 + i * 1.1}s` }}>
              <span>{heures}<small>{duree}</small></span><strong>{km}</strong>
            </li>
          ))}
        </ul>
      </div>
    </div>
  )
}
