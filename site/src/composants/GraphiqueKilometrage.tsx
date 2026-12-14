import { useMemo, useState } from 'react'
import { Area, AreaChart, CartesianGrid, Tooltip, XAxis, YAxis, type TooltipContentProps } from 'recharts'
import { PERIODES, surPeriode, type Periode } from '../donnees/kilometrage'
import type { PointKilometrage } from '../donnees/types'
import { nombre } from '../format'
import styles from './GraphiqueKilometrage.module.css'
import { Panneau } from './Panneau'

const date = (t: number, options: Intl.DateTimeFormatOptions) => new Date(t).toLocaleDateString('fr-FR', options)

/** Repères de l'axe du temps : chaque jour, chaque semaine ou un mois sur deux. */
function reperes(points: { t: number }[], periode: Periode): number[] {
  if (periode === 'semaine') return points.slice(1).map((p) => p.t)
  if (periode === 'mois') return points.filter((_, i) => (points.length - 1 - i) % 7 === 0).map((p) => p.t)
  return points.filter((p) => { const d = new Date(p.t); return d.getDate() === 1 && d.getMonth() % 2 === 1 }).map((p) => p.t)
}

const FORMAT_REPERE: Record<Periode, Intl.DateTimeFormatOptions> = {
  semaine: { weekday: 'short' },
  mois: { day: 'numeric', month: 'short' },
  annee: { month: 'short' },
}

/** Évolution du kilométrage (EF-21) et distances parcourues (EF-22). */
export function GraphiqueKilometrage({ historique }: { historique: PointKilometrage[] }) {
  const [periode, setPeriode] = useState<Periode>('semaine')
  const resume = useMemo(() => surPeriode(historique, periode), [historique, periode])
  const donnees = useMemo(
    () => resume.points.map((p, i, tous) => ({ t: p.jour.getTime(), km: p.kilometrage, jour: i ? p.kilometrage - tous[i - 1].kilometrage : null })),
    [resume],
  )
  const bas = donnees[0]?.km ?? 0, haut = donnees.at(-1)?.km ?? 0
  // Sans kilomètre parcouru, une seule graduation suffit
  const graduations = haut > bas ? [bas, Math.round((bas + haut) / 2), haut] : [bas]
  const libelle = PERIODES[periode].libelle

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
          <XAxis dataKey="t" type="number" scale="time" domain={['dataMin', 'dataMax']} ticks={reperes(donnees, periode)}
            tickFormatter={(t: number) => date(t, FORMAT_REPERE[periode])} tick={{ fill: '#b3b1bc', fontSize: 13 }}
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
        <div>
          <p className={styles.etiquette}>À ce rythme</p>
          <p className={styles.valeur}>≈ {nombre(resume.projectionAnnuelle)} km par an</p>
        </div>
      </div>
    </Panneau>
  )
}

function Bulle({ active, payload }: TooltipContentProps) {
  const point = active ? payload?.[0]?.payload as { t: number; km: number; jour: number | null } | undefined : undefined
  if (!point) return null
  return (
    <div className={styles.bulle}>
      <span className={styles.bulleDate}>{date(point.t, { weekday: 'long', day: 'numeric', month: 'long' })}</span>
      <span className={styles.bulleKm}>{nombre(point.km)} km</span>
      {point.jour != null && (
        <span className={styles.bulleDate}>{point.jour ? `+${nombre(point.jour)} km ce jour-là` : 'Pas de trajet ce jour-là'}</span>
      )}
    </div>
  )
}
