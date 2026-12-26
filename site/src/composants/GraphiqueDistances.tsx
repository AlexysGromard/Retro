import { useId, useState } from 'react'
import { Bar, BarChart, CartesianGrid, Rectangle, Tooltip, XAxis, YAxis, type BarShapeProps, type TooltipContentProps } from 'recharts'
import { avantSuivi, distances, graduations, moyenne, type Barre, type Pas } from '../donnees/kilometrage'
import type { PointKilometrage } from '../donnees/types'
import { date, kilometres, nombre, nomPeriode } from '../format'
import { Choix } from './Choix'
import styles from './Graphique.module.css'
import { Panneau } from './Panneau'

const NOMS: Record<Pas, string> = { jour: 'Jour', semaine: 'Semaine', mois: 'Mois' }

const TEXTES: Record<Pas, { enCours: string; precedente: string; /** Une barre sur combien porte une date */ repere: number }> = {
  jour: { enCours: "aujourd'hui", precedente: 'Hier', repere: 2 },
  semaine: { enCours: 'cette semaine', precedente: 'La semaine dernière', repere: 3 },
  mois: { enCours: 'ce mois-ci', precedente: 'Le mois dernier', repere: 2 },
}

const jourEtMois = (d: Date) => date(d, { day: 'numeric', month: 'long' })

/** Seulement un nom et des dates avant le premier relevé */
type Donnee = Pick<Barre, 'debut' | 'fin'> & Partial<Barre> & { nom: string; repere: string; vide?: number | null }

const estSuivie = (d: Donnee): d is Donnee & Barre => d.distance !== undefined

function repereDe(debut: Date, pas: Pas): string {
  if (pas === 'jour') return String(debut.getDate())
  return date(debut, pas === 'mois' ? { month: 'short' } : { day: 'numeric', month: 'short' })
}

/** Ce qui empêche de comparer cette barre aux autres. */
function remarque(b: Barre): string | null {
  const textes = [
    b.depuis && `kilomètres comptés depuis le ${jourEtMois(b.depuis)}, faute de relevé`,
    b.premierReleve && `premier relevé le ${jourEtMois(b.premierReleve)}`,
    b.jusqua && `pas de relevé après le ${jourEtMois(b.jusqua)}`,
  ].filter(Boolean).join(' ; ')
  return textes ? textes[0].toUpperCase() + textes.slice(1) : null
}

function Remarque({ barre }: { barre: Barre }) {
  const texte = remarque(barre)
  return texte && <span className={styles.note}>{texte}</span>
}

const valeur = (b: Barre) => (b.distance === null ? 'Sans relevé' : `${kilometres(b.distance)} km`)

/** Distances parcourues par jour, semaine ou mois (EF-22). */
export function GraphiqueDistances({ historique, maintenant }: { historique: PointKilometrage[]; maintenant: Date }) {
  const [pas, setPas] = useState<Pas>('semaine')
  const id = useId()
  const textes = TEXTES[pas]
  const barres = distances(historique, pas, maintenant)
  const enCours = barres.at(-1), precedente = barres.at(-2), habituelle = moyenne(barres)
  if (!enCours) return null
  const echelle = graduations(Math.max(...barres.map((b) => b.distance ?? 0)))
  const avant = avantSuivi(barres, pas)
  const donnees: Donnee[] = [...avant, ...barres].map((b, i, toutes) => ({
    ...b,
    nom: nomPeriode(pas, b.debut, b.fin, maintenant),
    repere: (toutes.length - 1 - i) % textes.repere === 0 ? repereDe(b.debut, pas) : '',
    vide: 'distance' in b && b.distance === null ? echelle.at(-1) : null, // sans relevé : hachures sur toute la hauteur
  }))
  const sansReleve = barres.some((b) => b.distance === null), groupees = barres.some((b) => b.depuis)

  return (
    <Panneau titre="Distances" actions={<Choix nom="Regrouper par" options={NOMS} choisi={pas} onChoisir={setPas} />}>
      <div>
        {enCours.distance === null
          ? <p className={styles.libelle}>Pas encore de relevé {textes.enCours}</p>
          : <>
              <p className={styles.parcourus}>{kilometres(enCours.distance)} <span>km</span></p>
              <p className={styles.libelle}>{textes.enCours}</p>
            </>}
        <Remarque barre={enCours} />
      </div>
      <figure className={styles.graphique} aria-label={`Distances par ${pas}. Les flèches passent d'une barre à l'autre.`}>
        <BarChart responsive data={donnees} style={{ width: '100%', height: 220 }} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
          <defs>
            <Hachures id={`${id}-vide`} trait="#4a4954" />
            <Hachures id={`${id}-groupee`} fond="#ff7a7240" trait="#ff7a72" />
          </defs>
          <CartesianGrid vertical={false} stroke="#26262e" />
          <XAxis dataKey="nom" interval={0} tickFormatter={(_, i: number) => donnees[i]?.repere ?? ''}
            tick={{ fill: '#b3b1bc', fontSize: 13 }} tickLine={false} axisLine={{ stroke: '#4a4954' }} tickMargin={8} />
          <YAxis ticks={echelle} domain={[0, echelle.at(-1) ?? 1]} tickFormatter={nombre}
            tick={{ fill: '#b3b1bc', fontSize: 12 }} tickLine={false} axisLine={false} width={44} />
          <Tooltip content={Bulle} cursor={{ fill: '#ffffff12', stroke: 'none' }} isAnimationActive={false} />
          <Bar dataKey="vide" stackId="barre" maxBarSize={24} fill={`url(#${id}-vide)`} isAnimationActive={false} />
          <Bar dataKey="distance" stackId="barre" maxBarSize={24} isAnimationActive={false}
            shape={(b: BarShapeProps) => (
              <Rectangle x={b.x} y={b.y} width={b.width} height={b.height} radius={[4, 4, 0, 0]}
                fill={(b.payload as Donnee).depuis ? `url(#${id}-groupee)` : b.isActive ? '#ffb3ad' : '#ff7a72'} />
            )} />
        </BarChart>
      </figure>
      {(sansReleve || groupees || avant.length > 0) && (
        <p className={styles.legende}>
          {avant.length > 0 && !enCours.premierReleve && <span>Rien avant le {jourEtMois(barres[0].premierReleve ?? barres[0].debut)}, début du suivi</span>}
          {sansReleve && <span><Carre id={`${id}-l-vide`} trait="#4a4954" />Sans relevé</span>}
          {groupees && <span><Carre id={`${id}-l-groupee`} fond="#ff7a7240" trait="#ff7a72" />Compte aussi des jours sans relevé</span>}
        </p>
      )}
      {precedente && <div className={styles.chiffres}>
        <div>
          <p className={styles.etiquette}>{textes.precedente}</p>
          <p className={styles.valeur}>{valeur(precedente)}</p>
          <Remarque barre={precedente} />
        </div>
        {habituelle !== null && (
          <div>
            <p className={styles.etiquette}>Moyenne</p>
            <p className={styles.valeur}>{nombre(habituelle)} km par {pas}</p>
          </div>
        )}
      </div>}
      <details className={styles.detail}>
        <summary>Voir le détail</summary>
        <table className={styles.tableau}>
          <thead><tr><th scope="col">{NOMS[pas]}</th><th scope="col">Distance</th></tr></thead>
          <tbody>
            {barres.toReversed().map((b) => (
              <tr key={b.debut.getTime()}>
                <th scope="row">{nomPeriode(pas, b.debut, b.fin, maintenant)}{b.enCours && ' (en cours)'}<Remarque barre={b} /></th>
                <td>{valeur(b)}</td>
              </tr>
            ))}
          </tbody>
          <tfoot><tr><th scope="row">Total</th><td>{kilometres(barres.reduce((somme, b) => somme + (b.distance ?? 0), 0))} km</td></tr></tfoot>
        </table>
      </details>
    </Panneau>
  )
}

/** Motif rayé : se distingue sans la couleur. */
function Hachures({ id, fond = 'transparent', trait }: { id: string; fond?: string; trait: string }) {
  return (
    <pattern id={id} width={6} height={6} patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
      <rect width={6} height={6} fill={fond} />
      <rect width={2} height={6} fill={trait} />
    </pattern>
  )
}

function Carre({ id, ...motif }: { id: string; fond?: string; trait: string }) {
  return (
    <svg width={14} height={14} aria-hidden="true">
      <defs><Hachures id={id} {...motif} /></defs>
      <rect width={14} height={14} rx={3} fill={`url(#${id})`} />
    </svg>
  )
}

function Bulle({ active, payload }: TooltipContentProps) {
  const barre = active ? payload?.[0]?.payload as Donnee | undefined : undefined
  return (
    // Toujours présent : un lecteur d'écran n'annonce que ce qui change dans une zone déjà là
    <div role="status" className={barre && styles.bulle}>
      {barre && (
        <>
          <span className={styles.bulleDate}>{barre.nom}{barre.enCours && ' (en cours)'}</span>
          {estSuivie(barre)
            ? <>
                <span className={styles.bulleKm}>{valeur(barre)}</span>
                {remarque(barre) && <span className={styles.bulleDate}>{remarque(barre)}</span>}
              </>
            : <span>Avant le premier relevé</span>}
        </>
      )}
    </div>
  )
}
