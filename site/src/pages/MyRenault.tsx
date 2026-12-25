import { useEffect, useEffectEvent, useState, type FormEvent } from 'react'
import { ApiMuette } from '../composants/ApiMuette'
import { Bouton } from '../composants/Bouton'
import { Depart } from '../composants/Depart'
import { Panneau } from '../composants/Panneau'
import { demanderPasskey, enMois } from '../donnees/acces'
import {
  A_VALIDER, abandonnerConnexion, attendLaCollecte, choisirVoitures, cocheesAuDepart, connecterRenault, demanderCode,
  deconnecterRenault, donnerCode, jamaisChoisi, lireRenault, type EtatRenault,
} from '../donnees/renault'
import { useActualisation } from '../donnees/useActualisation'
import { useDemande } from '../donnees/useDemande'
import styles from './Compte.module.css'

/** Connexion à My Renault, puis choix des voitures à suivre (EF-41). L'API sait où en est la connexion. */
export function MyRenault({ onChange }: { onChange: () => void }) {
  const { donnees: etat, erreur: coupure, reessayer } = useActualisation('renault', lireRenault, attendLaCollecte)
  const [reconnexion, setReconnexion] = useState(false)
  const [parti, setParti] = useState<string>()
  const demande = useDemande()
  // La collecte peut changer le statut à tout moment : l'accueil doit dire la même chose que cette page
  const signaler = useEffectEvent(onChange)
  const statut = etat?.statut
  useEffect(() => {
    if (statut !== undefined) signaler()
  }, [statut])

  const relire = () => {
    reessayer()
    onChange()
  }

  /** Relit l'état après chaque essai, même raté : la réponse a pu se perdre. */
  async function agir(action: (annulation: AbortSignal) => Promise<unknown>, passkey = false): Promise<boolean> {
    setParti(undefined)
    const reussi = await demande.lancer(passkey ? 'connexion' : 'modification', action)
    relire()
    return reussi
  }

  if (!etat) return <main className={styles.page}>{coupure && <ApiMuette onReessayer={reessayer} />}</main>
  const occupe = demande.enCours !== undefined
  const connecte = etat.statut === 'active' || etat.statut === 'a_valider'
  const commun = { etat, occupe, agir }
  return (
    <main className={styles.page}>
      <a className={styles.retour} href="#">← Ma voiture</a>
      <h1 className={styles.titre}>{connecte ? 'Mes voitures' : 'Connecter ma voiture'}</h1>
      <p role="status" className={styles.annonce}>{!etat.statut && parti}</p>
      {etat.adresses
        ? <Code {...commun} adresses={etat.adresses} onFini={() => setReconnexion(false)} />
        : connecte && !reconnexion
          ? <Voitures {...commun} />
          : <Connexion {...commun} onFini={() => setReconnexion(false)} />}
      {demande.enCours === 'connexion' && <Bouton discret onClick={demande.annuler}>Annuler</Bouton>}
      <p role="alert" className={styles.erreur}>{demande.erreur}</p>
      {connecte && !etat.adresses && (
        <button type="button" className={styles.discret} disabled={occupe} onClick={() => setReconnexion(!reconnexion)}>
          {reconnexion ? 'Garder ma connexion actuelle' : 'Me reconnecter, ou changer de compte My Renault'}
        </button>
      )}
      {etat.statut && !etat.adresses && !occupe && !reconnexion && (
        <Depart titre="Déconnecter My Renault" resume="Arrête les relevés. Votre historique reste consultable."
          action="Déconnecter" compte={etat.compte} sessions={connecte} agir={deconnecterRenault} onEchec={relire}
          onFini={(fermer) => {
            setParti(`My Renault est déconnecté, et votre historique est gardé.${fermer ? ' Rétro demande aussi à Renault de fermer vos sessions.' : ''}`)
            relire()
          }}>
          <p>
            Rétro efface l'accès à votre compte My Renault et ne relève plus vos voitures : les trajets faits ensuite ne
            seront pas enregistrés. Vous pourrez vous reconnecter plus tard et retrouver votre historique.
          </p>
        </Depart>
      )}
    </main>
  )
}

const PASSKEY_DEMANDEE = "Votre appareil vous demandera d'abord votre passkey."

interface Etape {
  etat: EtatRenault
  occupe: boolean
  agir: (action: (annulation: AbortSignal) => Promise<unknown>, passkey?: boolean) => Promise<boolean>
}

/** Redemande la passkey si elle date. À part : après l'envoi d'un mot de passe, « Annuler » n'arrêterait plus Renault. */
async function confirmer({ confirme }: EtatRenault, agir: Etape['agir']): Promise<boolean> {
  return confirme || agir((annulation) => demanderPasskey('connexion', annulation), true)
}

function Connexion({ etat, occupe, agir, onFini }: Etape & { onFini: () => void }) {
  const [identifiant, setIdentifiant] = useState('')
  const [motDePasse, setMotDePasse] = useState('')

  async function connecter(evenement: FormEvent) {
    evenement.preventDefault()
    if (!(await confirmer(etat, agir))) return
    const reussi = await agir(() => connecterRenault(identifiant, motDePasse))
    setMotDePasse('')
    if (reussi) onFini()
  }

  return (
    <>
      <Panneau titre="Ce que Rétro fait de votre mot de passe">
        <ul className={styles.explications}>
          <li>Il est transmis à Renault pour ouvrir la connexion. <strong>Rétro ne l'enregistre jamais.</strong></li>
          <li>Si Renault demande un code envoyé par e-mail, Rétro garde le mot de passe en mémoire le temps que vous le tapiez, dix minutes au plus.</li>
          <li>Renault donne en échange un accès à votre compte. Rétro le garde chiffré, et s'en sert pour lire le kilométrage, la position, le carburant et l'autonomie. Il n'envoie à la voiture que l'appel de phares et le klaxon, quand vous les demandez et les confirmez.</li>
        </ul>
        <p className={styles.doux}>Rétro est un projet indépendant, qui n'est pas fait par Renault.</p>
      </Panneau>
      <Panneau titre="Ce que Rétro garde">
        <ul className={styles.explications}>
          <li>Les positions, les trajets et le kilométrage des voitures que vous choisirez, pour vous les montrer. Rien n'est vendu ni partagé.</li>
          <li>Les positions et les trajets sont effacés au bout de {enMois(12)}, ou de la durée choisie dans « Mon compte ».</li>
          <li><strong>Si d'autres personnes conduisent la voiture, prévenez-les :</strong> leurs trajets seront enregistrés aussi.</li>
        </ul>
        <p><a href="#donnees">Tout savoir sur vos données</a></p>
      </Panneau>
      <Panneau titre="Votre compte My Renault">
        <p className={styles.doux}>Les mêmes identifiants que dans l'application My Renault, où votre voiture doit déjà être ajoutée. Pour l'instant, Rétro n'accepte que les comptes ouverts en France.</p>
        {etat.pret ? (
          <form className={styles.saisie} onSubmit={(e) => void connecter(e)}>
            <label htmlFor="identifiant">Adresse e-mail</label>
            <input id="identifiant" type="email" value={identifiant} onChange={(e) => setIdentifiant(e.target.value)} disabled={occupe}
              autoComplete="off" autoCapitalize="none" autoCorrect="off" spellCheck={false} maxLength={254} required />
            <label htmlFor="mot-de-passe">Mot de passe</label>
            <input id="mot-de-passe" type="password" value={motDePasse} onChange={(e) => setMotDePasse(e.target.value)} disabled={occupe}
              autoComplete="off" maxLength={256} required />
            {!etat.confirme && <p className={styles.doux}>{PASSKEY_DEMANDEE}</p>}
            <div className={styles.boutons}>
              <Bouton type="submit" disabled={occupe}>{occupe ? 'Connexion en cours…' : 'Me connecter à My Renault'}</Bouton>
            </div>
          </form>
        ) : (
          <p role="status">La collecte n'a pas encore démarré. Au tout premier lancement, cela prend quelques secondes.</p>
        )}
      </Panneau>
    </>
  )
}

function Code({ etat, adresses, occupe, agir, onFini }: Etape & { adresses: string[]; onFini: () => void }) {
  const [code, setCode] = useState('')
  const [autre, setAutre] = useState(false)
  const [choix, setChoix] = useState(etat.adresse ?? 0)

  async function valider(evenement: FormEvent) {
    evenement.preventDefault()
    if (await agir(() => donnerCode(code))) onFini()
    else setCode('')
  }

  async function envoyer(numero: number) {
    if (await agir(() => demanderCode(numero))) setAutre(false)
  }

  const annuler = <Bouton discret disabled={occupe} onClick={() => void agir(abandonnerConnexion)}>Annuler</Bouton>
  if (etat.adresse === null || autre) {
    return (
      <Panneau titre="Où recevoir le code ?">
        <p className={styles.doux}>Renault veut vérifier que c'est bien vous, et vous envoie un code par e-mail.</p>
        <form className={styles.saisie} onSubmit={(e) => { e.preventDefault(); void envoyer(choix) }}>
          {adresses.map((adresse, i) => (
            <label key={i} className={styles.choix}>
              <input type="radio" name="adresse" checked={choix === i} onChange={() => setChoix(i)} disabled={occupe} /> {adresse}
            </label>
          ))}
          <div className={styles.boutons}>
            <Bouton type="submit" disabled={occupe}>{occupe ? 'Envoi…' : 'Envoyer le code'}</Bouton>
            {annuler}
          </div>
        </form>
      </Panneau>
    )
  }
  return (
    <Panneau titre="Tapez le code reçu par e-mail">
      <p className={styles.doux}>
        Renault vient d'envoyer un code à <strong>{adresses[etat.adresse]}</strong>. Il peut arriver dans les courriers
        indésirables. Seul le dernier code reçu est valable.
      </p>
      <form className={styles.saisie} onSubmit={(e) => void valider(e)}>
        <label htmlFor="code">Code</label>
        <input id="code" value={code} onChange={(e) => setCode(e.target.value)} disabled={occupe} inputMode="numeric"
          autoComplete="one-time-code" autoCorrect="off" spellCheck={false} maxLength={20}
          pattern="\s*([0-9A-Za-z]\s*){4,12}" title="Le code reçu, sans autre texte" required autoFocus />
        <div className={styles.boutons}>
          <Bouton type="submit" disabled={occupe}>{occupe ? 'Patientez…' : 'Valider'}</Bouton>
          <Bouton discret disabled={occupe} onClick={() => adresses.length > 1 ? setAutre(true) : void envoyer(etat.adresse ?? 0)}>
            Recevoir un nouveau code
          </Bouton>
          {annuler}
        </div>
      </form>
    </Panneau>
  )
}

function Voitures({ etat, occupe, agir }: Etape) {
  const [coches, setCoches] = useState<number[]>()
  const { vehicules } = etat
  const cochees = coches ?? cocheesAuDepart(vehicules)
  const premiereFois = jamaisChoisi(vehicules)

  async function enregistrer(evenement: FormEvent) {
    evenement.preventDefault()
    if (await confirmer(etat, agir) && await agir(() => choisirVoitures(etat.compte, cochees))) location.hash = ''
  }

  if (!etat.listee && etat.statut === 'a_valider') {
    return <Panneau titre="Renault attend quelque chose de vous"><p role="status" className={styles.doux}>{A_VALIDER}</p></Panneau>
  }
  if (!etat.listee || !vehicules.length) {
    return (
      <Panneau titre={etat.listee ? 'Aucune voiture' : 'Recherche de vos voitures…'}>
        <p role="status" className={styles.doux}>
          {etat.listee
            ? 'Ce compte My Renault ne contient aucune voiture. Ajoutez la vôtre dans l\'application My Renault, puis reconnectez-vous ici. Vérifiez aussi que c\'est le bon compte.'
            : 'Votre compte est connecté. Vos voitures s\'afficheront ici dans quelques secondes. Si rien ne vient après deux minutes, Renault ne répond pas ou la collecte est arrêtée : Rétro réessaiera tout seul.'}
        </p>
      </Panneau>
    )
  }
  return (
    <Panneau titre={premiereFois ? 'Quelles voitures suivre ?' : 'Voitures suivies'}>
      <p className={styles.doux}>Rétro relève régulièrement le kilométrage et la position des voitures cochées. Décocher une voiture garde son historique. Si d'autres la conduisent, prévenez-les : leurs trajets sont enregistrés aussi.</p>
      <form className={styles.saisie} onSubmit={(e) => void enregistrer(e)}>
        {vehicules.map((v) => (
          <label key={v.id} className={styles.choix}>
            <input type="checkbox" checked={cochees.includes(v.id)} disabled={occupe}
              onChange={(e) => setCoches(e.target.checked ? [...cochees, v.id] : cochees.filter((id) => id !== v.id))} />
            <span>
              {v.modele ?? `Voiture ${v.id}`}
              {v.transmet === false && <small className={styles.doux}>Ne transmet aucune donnée. Les services connectés sont peut-être désactivés dans l'application My Renault.</small>}
            </span>
          </label>
        ))}
        {!etat.confirme && <p className={styles.doux}>{PASSKEY_DEMANDEE}</p>}
        <div className={styles.boutons}>
          <Bouton type="submit" disabled={occupe || (premiereFois && !cochees.length)}>{premiereFois ? 'Suivre ces voitures' : 'Enregistrer'}</Bouton>
        </div>
      </form>
    </Panneau>
  )
}
