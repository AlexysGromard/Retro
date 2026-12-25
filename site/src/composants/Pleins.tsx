import { useState, type FormEvent } from 'react'
import { debutDe } from '../donnees/kilometrage'
import { CARBURANTS, consommation, litresAjoutes, type Carburant, type Correction } from '../donnees/pleins'
import { choisirCarburant, corriger, type PleinComplet } from '../donnees/reservoir'
import type { EtatVehicule } from '../donnees/types'
import { useDemande } from '../donnees/useDemande'
import { usePleins } from '../donnees/usePleins'
import { date, jourRelatif, kilometres, prix, prixAuLitre } from '../format'
import { Bouton } from './Bouton'
import styles from './Pleins.module.css'

const PAR_PAGE = 5
const LITRES_MAX = 200, MONTANT_MAX = 1000

/** Pleins reconnus d'après la jauge, avec leur station et leur prix estimés (EF-24), et leur correction (EF-25). */
export function Pleins({ vehiculeId, etat, maintenant }: { vehiculeId: number; etat: EtatVehicule; maintenant: Date }) {
  const [nombre, setNombre] = useState(PAR_PAGE)
  const { reservoir, pleins = [], enCours, erreur, relire } = usePleins(vehiculeId, etat, nombre, maintenant)
  const [ouvert, setOuvert] = useState<number>()
  const choix = useDemande()

  if (!reservoir) return erreur ? <Panne relire={relire} /> : null
  const { carburant, corrigeable } = reservoir
  const moyenne = consommation(reservoir.niveaux, reservoir.pleins)

  return (
    <section className={styles.pleins} aria-label="Pleins">
      <div className={styles.entete}>
        <h3 className={styles.titre}>Derniers pleins</h3>
        <label className={styles.carburant}>
          <span>Carburant</span>
          <select value={carburant ?? ''} disabled={Boolean(choix.enCours)} onChange={(e) => {
            const voulu = e.target.value as Carburant
            void choix.lancer('modification', () => choisirCarburant(vehiculeId, voulu)).then((fait) => { if (fait) relire() })
          }}>
            {!carburant && <option value="" disabled>À choisir</option>}
            {Object.entries(CARBURANTS).map(([valeur, nom]) => <option key={valeur} value={valeur}>{nom}</option>)}
          </select>
        </label>
      </div>
      {choix.erreur && <p role="alert" className={styles.alerte}>{choix.erreur}</p>}
      {erreur && <Panne relire={relire} />}
      {!carburant && <p>Choisissez ce que vous mettez dans la voiture : Rétro cherchera la station et le prix de chaque plein.</p>}
      <p className={styles.resume}>
        <Mois pleins={pleins} maintenant={maintenant} />
        {moyenne !== null && <span>environ <strong>{kilometres(moyenne)} L</strong> aux 100 km</span>}
      </p>
      {reservoir.pleins.length === 0 && <p className={styles.doux}>Aucun plein pour l'instant. Le prochain s'affichera ici quand la jauge aura remonté.</p>}
      <ul className={styles.liste}>
        {pleins.map((p) => {
          const id = p.plein.vuLe.getTime()
          return (
            <li key={id} className={styles.plein} data-ouvert={id === ouvert || undefined}>
              <button type="button" className={styles.ligne} aria-expanded={id === ouvert} onClick={() => setOuvert(id === ouvert ? undefined : id)}>
                <Ligne plein={p} maintenant={maintenant} />
              </button>
              {id === ouvert && (
                <div className={styles.detail}>
                  <Precisions plein={p} carburant={carburant} />
                  {corrigeable
                    ? <Formulaire key={JSON.stringify(p.correction)} vehiculeId={vehiculeId} plein={p} onFait={relire} />
                    : <p>Pour corriger ce plein, <a href="#compte">ouvrez d'abord vos positions</a>.</p>}
                </div>
              )}
            </li>
          )
        })}
      </ul>
      {reservoir.pleins.length > pleins.length && (
        <Bouton discret disabled={enCours} onClick={() => setNombre(Math.max(nombre, pleins.length) + PAR_PAGE)}>
          {enCours ? 'Chargement…' : 'Afficher plus de pleins'}
        </Bouton>
      )}
      <p className={styles.source}>
        Estimations d'après la jauge de la voiture et les prix affichés par les stations. Source des prix : prix-carburants.gouv.fr,
        ministère de l'Économie.
      </p>
    </section>
  )
}

function Panne({ relire }: { relire: () => void }) {
  return (
    <div role="alert" className={styles.alerte}>
      <p>Les pleins n'ont pas pu être lus.</p>
      <Bouton discret onClick={relire}>Réessayer</Bouton>
    </div>
  )
}

function Mois({ pleins, maintenant }: { pleins: PleinComplet[]; maintenant: Date }) {
  const duMois = pleins.filter((p) => p.le >= debutDe(maintenant, 'mois'))
  const payes = duMois.flatMap((p) => p.montant ?? [])
  if (!payes.length) return null
  const sansPrix = duMois.length - payes.length
  return (
    <span>
      <strong>{prix(payes.reduce((somme, m) => somme + m, 0))}</strong> ce mois-ci
      {sansPrix > 0 && `, sans compter ${sansPrix > 1 ? `${sansPrix} pleins dont le prix est inconnu` : 'un plein dont le prix est inconnu'}`}
    </span>
  )
}

const environ = (estime: boolean) => (estime ? 'environ ' : '')

function Ligne({ plein: { le, station, litres, prixLitre, montant, correction }, maintenant }: { plein: PleinComplet; maintenant: Date }) {
  return (
    <>
      <span className={styles.texte}>
        <span>{jourRelatif(le, maintenant)}</span>
        <span className={styles.doux}>{station ? [station.adresse, station.ville].filter(Boolean).join(', ') : 'Station inconnue'}</span>
        <span className={styles.doux}>
          {environ(correction.litres === undefined)}{kilometres(litres)} L{prixLitre !== null && ` à ${prixAuLitre(prixLitre)}`}
        </span>
      </span>
      {montant !== null && <span className={styles.montant}>{correction.montant === undefined && '≈ '}{prix(montant)}</span>}
    </>
  )
}

function Precisions({ plein: { plein, le, station, proches, prixConnus, prixLitre }, carburant }: { plein: PleinComplet; carburant: Carburant | null }) {
  const jour = date(le, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })
  return (
    <p>
      Vu le {jour}. La jauge est passée de {kilometres(plein.avant.litres)} à {kilometres(plein.apres.litres)} L.{' '}
      {carburant && !station && (!prixConnus ? "Rétro n'a pas les prix de ce jour-là." : proches.length
        ? "Rétro n'est pas sûr de la station : vous pouvez la préciser."
        : "Rétro n'a pas trouvé de station à cet endroit.")}
      {station && prixLitre === null && `Le prix du ${CARBURANTS[carburant!]} ce jour-là n'est pas connu.`}
    </p>
  )
}

/** « 32,5 » ou « 32.5 » ; undefined si le champ est vide, null s'il est incorrect */
function lireNombre(texte: string, maximum: number): number | undefined | null {
  if (!texte.trim()) return undefined
  const n = Number(texte.trim().replace(',', '.'))
  return n > 0 && n <= maximum ? n : null
}
const enChamp = (n: number | undefined) => (n === undefined ? '' : String(n).replace('.', ','))

function Formulaire({ vehiculeId, plein: { plein, station, proches, correction, montant }, onFait }: {
  vehiculeId: number; plein: PleinComplet; onFait: () => void
}) {
  const depart = correction.station ?? station?.id ?? ''
  // Rien tant que l'utilisateur n'a pas choisi : la station estimée peut arriver pendant qu'il remplit le reste
  const [choisie, setChoisie] = useState<string>()
  const [litres, setLitres] = useState(enChamp(correction.litres))
  const [paye, setPaye] = useState(enChamp(correction.montant))
  const [faute, setFaute] = useState<string>()
  const { enCours, erreur, lancer } = useDemande()
  const listees = station && !proches.some((s) => s.id === station.id) ? [station, ...proches] : proches

  async function enregistrer(nouvelle: Correction) {
    if (await lancer('modification', () => corriger(vehiculeId, plein.vuLe, nouvelle))) onFait()
  }

  function valider(evenement: FormEvent) {
    evenement.preventDefault()
    const l = lireNombre(litres, LITRES_MAX), m = lireNombre(paye, MONTANT_MAX)
    setFaute(l === null ? 'Vérifiez le nombre de litres.' : m === null ? 'Vérifiez le montant payé.' : undefined)
    if (l === null || m === null) return
    void enregistrer({ station: choisie === undefined || choisie === depart ? correction.station : choisie, litres: l, montant: m })
  }

  return (
    <form onSubmit={valider} className={styles.formulaire}>
      {listees.length > 0 && (
        <label>
          Station
          <select value={choisie ?? depart} onChange={(e) => setChoisie(e.target.value)}>
            <option value="">Autre ou inconnue</option>
            {listees.map((s) => <option key={s.id} value={s.id}>{[s.adresse, s.ville].filter(Boolean).join(', ')}</option>)}
          </select>
        </label>
      )}
      <label>
        Litres
        <input inputMode="decimal" autoComplete="off" value={litres} placeholder={`environ ${litresAjoutes(plein)}`} onChange={(e) => setLitres(e.target.value)} />
      </label>
      <label>
        Montant payé, en euros
        <input inputMode="decimal" autoComplete="off" value={paye} onChange={(e) => setPaye(e.target.value)}
          placeholder={montant === null || correction.montant !== undefined ? '' : `environ ${kilometres(montant)}`} />
      </label>
      {(faute ?? erreur) && <p role="alert" className={styles.alerte}>{faute ?? erreur}</p>}
      <div className={styles.boutons}>
        <Bouton type="submit" disabled={Boolean(enCours)}>Enregistrer</Bouton>
        {Object.values(correction).some((v) => v !== undefined) && (
          <Bouton discret disabled={Boolean(enCours)} onClick={() => void enregistrer({})}>Reprendre les estimations</Bouton>
        )}
      </div>
    </form>
  )
}
