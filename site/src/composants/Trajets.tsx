import { useState } from 'react'
import { auCompteur, minuit, type Pas } from '../donnees/kilometrage'
import { ancreDe, decaler, enDate, enTexte, plageDe, type Plage } from '../donnees/plage'
import type { PointKilometrage, Trajet } from '../donnees/types'
import { date, distance, duree, heure, heureApproximative, jourRelatif, kilometres, nomPeriode } from '../format'
import { Bouton } from './Bouton'
import { Choix } from './Choix'
import styles from './Trajets.module.css'

const GENRES = { derniers: 'Derniers', jour: 'Jour', semaine: 'Semaine', mois: 'Mois', dates: 'Dates' }
const VOISINES: Record<Pas, [string, string]> = {
  jour: ['Jour précédent', 'Jour suivant'],
  semaine: ['Semaine précédente', 'Semaine suivante'],
  mois: ['Mois précédent', 'Mois suivant'],
}
/** Au-delà, une longue période ralentirait l'écran */
const PAR_PAGE = 50

const aller = (ancre: string) => { location.hash = ancre }

/** Choix de la période (EF-14), liste des trajets et détail de celui qu'on ouvre (EF-15). */
export function Trajets({ plage, trajets, complet, erreur, onReessayer, historique, choisi, ouvert, onOuvrir, maintenant }: {
  /** null : les derniers trajets, sans période */
  plage: Plage | null
  /** Du plus récent au plus ancien */
  trajets: Trajet[]
  /** Faux tant que des trajets de la période peuvent manquer */
  complet: boolean
  erreur: boolean
  onReessayer: () => void
  historique: PointKilometrage[]
  /** Trajet mis en avant sur la carte */
  choisi: Trajet | undefined
  /** Trajet dont le détail est affiché */
  ouvert: Trajet | undefined
  onOuvrir: (id: string | undefined) => void
  maintenant: Date
}) {
  const cle = plage ? ancreDe(plage) : ''
  const [demandees, setDemandees] = useState({ cle, pages: 1 })
  const pages = demandees.cle === cle ? demandees.pages : 1
  const genre = plage?.genre ?? 'derniers'

  function choisirGenre(g: keyof typeof GENRES) {
    if (g === 'derniers') aller('#derniers')
    else if (g !== 'dates') aller(ancreDe(plageDe(g, maintenant)))
    else {
      const depart = plage ?? plageDe('mois', maintenant), aujourdhui = minuit(maintenant)
      aller(ancreDe({ genre: 'dates', debut: depart.debut, fin: depart.fin > aujourdhui && depart.debut <= aujourdhui ? aujourdhui : depart.fin }))
    }
  }

  return (
    <section className={styles.trajets} aria-label="Trajets">
      <div className={styles.entete}>
        <h3 className={styles.titre}>{plage ? 'Trajets' : 'Derniers trajets'}</h3>
        <Choix nom="Période des trajets" options={GENRES} choisi={genre} onChoisir={choisirGenre} />
      </div>
      {plage?.genre === 'dates' && <Dates plage={plage} maintenant={maintenant} />}
      {plage && plage.genre !== 'dates' && <Navigation plage={plage} pas={plage.genre} premier={historique[0]?.jour} maintenant={maintenant} />}
      {plage && !erreur && <p role="status" className={styles.total}><Total plage={plage} trajets={trajets} complet={complet} historique={historique} maintenant={maintenant} /></p>}
      {erreur && (
        <div role="alert" className={styles.erreur}>
          <p>{trajets.length ? 'Les trajets plus anciens' : 'Les trajets'} n'ont pas pu être lus.</p>
          <Bouton discret onClick={onReessayer}>Réessayer</Bouton>
        </div>
      )}
      {!plage && trajets.length === 0 && (
        <p className={styles.aucun}>Aucun trajet pour l'instant. Le prochain s'affichera ici après l'arrivée de la voiture.</p>
      )}
      <ul className={styles.liste}>
        {trajets.slice(0, pages * PAR_PAGE).map((t) => (
          <li key={t.id} data-choisi={t === choisi || undefined} className={styles.trajet}>
            <button type="button" aria-expanded={t === ouvert} className={styles.ligne} onClick={() => onOuvrir(t === ouvert ? undefined : t.id)}>
              <Ligne trajet={t} maintenant={maintenant} />
            </button>
            {t === ouvert && <Detail trajet={t} />}
          </li>
        ))}
      </ul>
      {trajets.length > pages * PAR_PAGE && <Bouton discret onClick={() => setDemandees({ cle, pages: pages + 1 })}>Afficher plus de trajets</Bouton>}
    </section>
  )
}

function Total({ plage, trajets, complet, historique, maintenant }: {
  plage: Plage; trajets: Trajet[]; complet: boolean; historique: PointKilometrage[]; maintenant: Date
}) {
  const nombre = `${trajets.length} trajet${trajets.length > 1 ? 's' : ''}`
  if (!complet) return trajets.length ? `${nombre}, recherche des plus anciens…` : 'Chargement…'
  if (trajets.length) return <><strong>{kilometres(trajets.reduce((somme, t) => somme + t.distanceKm, 0))} km</strong> en {nombre}</>
  const km = auCompteur(historique, plage.debut, plage.fin)
  if (km === 0) return 'Aucun trajet pendant cette période.'
  // Le compteur peut être en avance sur la position. Il compte aussi au jour du relevé, parfois après l'arrivée.
  const raison = plage.fin >= minuit(maintenant) ? 'un trajet est peut-être en cours' : 'les positions manquent, ou le trajet est affiché plus tôt'
  return `Aucun trajet arrivé pendant cette période. Le compteur a pourtant augmenté de ${kilometres(km)} km : ${raison}.`
}

function Navigation({ plage, pas, premier, maintenant }: { plage: Plage; pas: Pas; premier: Date | undefined; maintenant: Date }) {
  const [precedente, suivante] = VOISINES[pas]
  return (
    <div className={styles.navigation}>
      <button type="button" aria-label={precedente} className={styles.fleche} disabled={!premier || plage.debut <= premier}
        onClick={() => aller(ancreDe(decaler(plage, -1)))}>‹</button>
      <p aria-live="polite" className={styles.periode}>{nomPeriode(pas, plage.debut, plage.fin, maintenant)}</p>
      <button type="button" aria-label={suivante} className={styles.fleche} disabled={plage.fin >= minuit(maintenant)}
        onClick={() => aller(ancreDe(decaler(plage, 1)))}>›</button>
    </div>
  )
}

function Dates({ plage, maintenant }: { plage: Plage; maintenant: Date }) {
  const ancre = ancreDe(plage)
  const [saisie, setSaisie] = useState({ ancre, du: enTexte(plage.debut), au: enTexte(plage.fin) })
  // L'adresse a changé sans passer par ces champs : bouton « précédent » du navigateur
  const { du, au } = saisie.ancre === ancre ? saisie : { du: enTexte(plage.debut), au: enTexte(plage.fin) }
  const debut = enDate(du), fin = enDate(au)

  function changer(nouvelle: { du: string; au: string }) {
    const d = enDate(nouvelle.du), f = enDate(nouvelle.au)
    // Une date à moitié saisie ne change rien
    const suivante = d && f && d <= f ? ancreDe({ genre: 'dates', debut: d, fin: f }) : ancre
    setSaisie({ ancre: suivante, ...nouvelle })
    aller(suivante)
  }

  return (
    <div className={styles.dates}>
      <label>Du <input type="date" value={du} max={enTexte(maintenant)} onChange={(e) => changer({ du: e.target.value, au })} /></label>
      <label>au <input type="date" value={au} max={enTexte(maintenant)} onChange={(e) => changer({ du, au: e.target.value })} /></label>
      {debut && fin && debut > fin && <p role="alert">La seconde date doit suivre la première.</p>}
    </div>
  )
}

function Ligne({ trajet: t, maintenant }: { trajet: Trajet; maintenant: Date }) {
  const details = [jourRelatif(t.debut, maintenant)]
  // Une durée déduite de la distance n'apprendrait rien
  if (!t.departApproximatif) details.push(duree(t.debut, t.fin))
  if (t.allerRetour) details.push('aller-retour')
  if (t.provisoire) details.push("peut encore s'allonger")
  return (
    <>
      <span aria-hidden="true" className={styles.pastille} />
      <span className={styles.heures}>
        <span>{t.departApproximatif ? heureApproximative(t.debut) : heure(t.debut)} → {heure(t.fin)}</span>
        <span className={styles.precisions}>{details.join(' · ')}</span>
        {t.coupure && <span className={styles.alerte}>Des relevés ont manqué : il y a peut-être eu plusieurs trajets.</span>}
      </span>
      <span className={styles.distance}>{distance(t.distanceKm)}</span>
    </>
  )
}

const jourEntier = (d: Date) => date(d, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })

function Detail({ trajet: t }: { trajet: Trajet }) {
  return (
    <div className={styles.detail}>
      <dl>
        <dt>Départ</dt>
        <dd>{jourEntier(t.debut)}, {t.departApproximatif ? heureApproximative(t.debut) : heure(t.debut)}</dd>
        <dt>Arrivée</dt>
        <dd>{jourEntier(t.fin)}, {heure(t.fin)}</dd>
        <dt>Durée</dt>
        <dd>{t.departApproximatif ? "Inconnue : l'heure de départ est déduite de la distance" : duree(t.debut, t.fin)}</dd>
        <dt>Distance</dt>
        <dd>{distance(t.distanceKm)}</dd>
      </dl>
      <p>
        {t.allerRetour
          ? 'La voiture est revenue à son point de départ. Rétro ne sait pas où elle est allée entre-temps.'
          : 'La carte relie le départ et l\'arrivée en ligne droite : Rétro ne connaît pas la route suivie.'}
      </p>
    </div>
  )
}
