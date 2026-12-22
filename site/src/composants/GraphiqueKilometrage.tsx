import { useMemo, useState } from 'react'
import { Area, AreaChart, CartesianGrid, Tooltip, XAxis, YAxis, type TooltipContentProps } from 'recharts'
import { joursEntre, PERIODES, surPeriode, type Periode } from '../donnees/kilometrage'
import type { PointKilometrage } from '../donnees/types'
import { nombre } from '../format'
import styles from './GraphiqueKilometrage.module.css'
import { Panneau } from './Panneau'

const date = (t: number, options: Intl.DateTimeFormatOptions) => new Date(t).toLocaleDateString('fr-FR', options)

/**
 * Repères de l'axe du temps, selon la durée réellement affichée : au début, l'historique est plus court que la période.
 * Chaque jour, puis chaque semaine, chaque mois et un mois sur deux.
 */
function reperes(points: Donnee[]): { dates: number[]; format: Intl.DateTimeFormatOptions } {
  const fin = points.at(-1)?.t ?? 0
  const jours = points.length ? joursEntre(new Date(points[0].t), new Date(fin)) : 0
  const dates = (garder: (d: Date) => boolean) => points.slice(1).map((p) => p.t).filter((t) => garder(new Date(t)))
  if (jours <= 8) return { dates: dates(() => true), format: { weekday: 'short' } }
  if (jours <= 45) return { dates: dates((d) => joursEntre(d, new Date(fin)) % 7 === 0), format: { day: 'numeric', month: 'short' } }
  return { dates: dates((d) => d.getDate() === 1 && (jours <= 200 || d.getMonth() % 2 === 1)), format: { month: 'short' } }
}

interface Donnee {
  t: number
  km: number
  /** Distance depuis le point précédent ; null pour le premier */
  distance: number | null
  /** Date du point précédent, si des jours sans relevé les séparent */
  precedent: number | null
  premierReleve: boolean
}

function enDonnees(points: PointKilometrage[]): Donnee[] {
  return points.map((p, i) => {
    const avant = points[i - 1]
    return {
      t: p.jour.getTime(),
      km: p.kilometrage,
      distance: avant ? p.kilometrage - avant.kilometrage : null,
      precedent: avant && joursEntre(avant.jour, p.jour) > 1 ? avant.jour.getTime() : null,
      premierReleve: p.premierReleve ?? false,
    }
  })
}

/** Évolution du kilométrage (EF-21) et distances parcourues (EF-22). */
export function GraphiqueKilometrage({ historique }: { historique: PointKilometrage[] }) {
  const [periode, setPeriode] = useState<Periode>('semaine')
  const resume = useMemo(() => surPeriode(historique, periode), [historique, periode])
  const donnees = useMemo(() => enDonnees(resume.points), [resume])
  const axe = reperes(donnees)
  const bas = donnees[0]?.km ?? 0, haut = donnees.at(-1)?.km ?? 0
  // Sans kilomètre parcouru, une seule graduation suffit
  const graduations = haut > bas ? [bas, Math.round((bas + haut) / 2), haut] : [bas]
  const libelle = resume.depuis
    ? `depuis le ${date(resume.depuis.getTime(), { day: 'numeric', month: 'long' })}`
    : PERIODES[periode].libelle

  const choixPeriode = (
    <div role="group" aria-label="Période" className={styles.periodes}>
      {(Object.keys(PERIODES) as Periode[]).map((p) => (
        <button key={p} type="button" aria-pressed={p === periode} className={styles.periode} onClick={() => setPeriode(p)}>
          {PERIODES[p].nom}
        </button>
      ))}
    </div>
  )

  return (
    <Panneau titre="Kilométrage" actions={choixPeriode}>
      <div>
        <p className={styles.parcourus}>+{nombre(resume.parcourus)} <span>km</span></p>
        <p className={styles.libelle}>parcourus {libelle}</p>
      </div>
      <figure className={styles.graphique} aria-label={`Kilométrage ${libelle} : de ${nombre(bas)} à ${nombre(haut)} km`}>
        <AreaChart responsive data={donnees} style={{ width: '100%', height: 248 }} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
          <CartesianGrid vertical={false} stroke="#26262e" />
          <XAxis dataKey="t" type="number" scale="time" domain={['dataMin', 'dataMax']} ticks={axe.dates}
            tickFormatter={(t: number) => date(t, axe.format)} tick={{ fill: '#b3b1bc', fontSize: 13 }}
            tickLine={false} axisLine={false} tickMargin={8} />
          <YAxis domain={['dataMin', 'dataMax']} ticks={graduations} tickFormatter={nombre}
            tick={{ fill: '#b3b1bc', fontSize: 12 }} tickLine={false} axisLine={false} width={56} />
          <Tooltip content={Bulle} cursor={{ stroke: '#ffffff4d' }} isAnimationActive={false} />
          <Area dataKey="km" type="monotone" stroke="#ff7a72" strokeWidth={2.5} fill="#f25c5d" fillOpacity={0.14}
            isAnimationActive={false} activeDot={{ r: 6, fill: '#ff7a72', stroke: '#131318', strokeWidth: 3 }} />
        </AreaChart>
      </figure>
      <div className={styles.chiffres}>
        <div>
          <p className={styles.etiquette}>Moyenne</p>
          <p className={styles.valeur}>{nombre(resume.moyenneParJour)} km par jour</p>
        </div>
        {resume.projectionAnnuelle !== null && (
          <div>
            <p className={styles.etiquette}>À ce rythme</p>
            <p className={styles.valeur}>≈ {nombre(resume.projectionAnnuelle)} km par an</p>
          </div>
        )}
      </div>
    </Panneau>
  )
}

function Bulle({ active, payload }: TooltipContentProps) {
  const point = active ? payload?.[0]?.payload as Donnee | undefined : undefined
  if (!point) return null
  const quand = point.precedent ? `depuis le ${date(point.precedent, { day: 'numeric', month: 'long' })}` : 'ce jour-là'
  return (
    <div className={styles.bulle}>
      <span className={styles.bulleDate}>
        {point.premierReleve ? 'Premier relevé' : date(point.t, { weekday: 'long', day: 'numeric', month: 'long' })}
      </span>
      <span className={styles.bulleKm}>{nombre(point.km)} km</span>
      {point.distance != null && (
        <span className={styles.bulleDate}>{point.distance ? `+${nombre(point.distance)} km ${quand}` : `Pas de trajet ${quand}`}</span>
      )}
    </div>
  )
}
