import { useState, type FormEvent } from 'react'
import { ApiMuette } from '../composants/ApiMuette'
import { Bouton } from '../composants/Bouton'
import { Conservation } from '../composants/Conservation'
import { Depart } from '../composants/Depart'
import { Export } from '../composants/Export'
import { Panneau } from '../composants/Panneau'
import { Positions } from '../composants/Positions'
import { Verification } from '../composants/Verification'
import {
  choisirDuree, confirmer, creerCodes, demanderPasskey, fermeraitPositions, lireCompte, renommerPasskey, supprimerCompte, supprimerPasskey,
  verifierPasskeys,
  type CodesCrees, type Demande, type Passkey, type StatutRenault,
} from '../donnees/acces'
import { useActualisation } from '../donnees/useActualisation'
import { useDemande } from '../donnees/useDemande'
import { enDate, enDateEtHeure } from '../format'
import styles from './Compte.module.css'

/** Passkeys, codes de récupération et suppression du compte (EF-45). Les modifier demande une passkey vérifiée il y a peu (EF-47, EF-48). */
export function Compte({ renault, onCodes, onChange }: {
  renault: StatutRenault | null; onCodes: (codes: CodesCrees) => void
  /** Les rappels des autres pages dépendent de ce compte */
  onChange: () => void
}) {
  const { donnees: compte, erreur: coupure, reessayer } = useActualisation('compte', lireCompte)
  const { enCours, erreur, lancer, annuler } = useDemande()
  const [ouverte, setOuverte] = useState<{ id: number; pour: 'renommer' | 'supprimer' }>()

  const occupe = enCours !== undefined

  async function modifier(demande: Demande, agir: (annulation: AbortSignal) => Promise<unknown>) {
    if (await lancer(demande, agir)) setOuverte(undefined)
    actualiser()
  }

  function actualiser() {
    reessayer()
    onChange()
  }

  if (!compte) {
    return <main className={styles.page}>{coupure && <ApiMuette onReessayer={reessayer} />}</main>
  }
  const { identifiant, confirme, passkeys, codesRestants, codesGardes, positions, transmissible } = compte
  const chiffrees = positions !== 'sans_cle'
  // Créés avant la clé des positions, ou sans pouvoir l'ouvrir
  const codesSansPositions = chiffrees && !compte.codesOuvrentPositions
  const codesAnciens = codesSansPositions && codesRestants > 0
  const codesBons = codesRestants > 0 && codesGardes && !codesAnciens
  return (
    <main className={styles.page}>
      <a className={styles.retour} href="#">← Ma voiture</a>
      <h1 className={styles.titre}>Mon compte</h1>
      <p className={styles.doux}>{identifiant}</p>
      {!confirme && (
        <section className={styles.confirmation}>
          <p>Pour modifier votre compte, confirmez que c'est bien vous.</p>
          <Bouton disabled={occupe} onClick={() => void modifier('connexion', (a) => confirmer(a))}>
            Confirmer avec ma passkey
          </Bouton>
          <a className={styles.lien} href="#recuperation">J'ai perdu ma passkey</a>
        </section>
      )}
      {occupe && enCours !== 'modification' && (
        <section className={styles.confirmation}>
          <p role="status">En attente de votre appareil…</p>
          <Bouton discret onClick={annuler}>Annuler</Bouton>
        </section>
      )}
      <p role="alert" className={styles.erreur}>{erreur}</p>

      {compte.aVerifier && (
        <Verification compte={compte} occupe={occupe}
          onVerifier={(perdues) => void modifier('modification', () => verifierPasskeys(identifiant, passkeys, perdues))} />
      )}

      <Positions compte={compte} onChange={actualiser} />

      <Conservation mois={compte.moisPositions} modifiable={confirme} occupe={occupe}
        onChoisir={(mois) => void modifier('modification', () => choisirDuree(identifiant, compte.moisPositions, mois))} />

      <Panneau titre="Passkeys" precision={passkeys.length > 1 && `${passkeys.length} passkeys`}>
        <p className={styles.doux}>
          {passkeys.length === 1
            ? 'Ajoutez-en une seconde, par exemple sur votre téléphone : vous garderez votre compte si vous perdez cet appareil.'
            : 'Supprimez celles que vous n\'avez plus ou que vous ne reconnaissez pas. Les autres appareils connectés seront alors déconnectés.'}
        </p>
        <ul className={styles.liste}>
          {passkeys.map((passkey) => (
            <li key={passkey.id} className={styles.passkey}>
              {ouverte?.id === passkey.id && ouverte.pour === 'renommer' ? (
                <Renommer passkey={passkey} occupe={occupe} onAnnuler={() => setOuverte(undefined)}
                  onNom={(nom) => void modifier('modification', () => renommerPasskey(passkey.id, nom))} />
              ) : (
                <>
                  <div className={styles.description}>
                    <p className={styles.nom}>
                      {passkey.nom} {passkey.actuelle && <span className={styles.actuelle}>Cette connexion</span>}
                      {chiffrees && !passkey.ouvrePositions && <span className={styles.actuelle}>N'ouvre pas vos positions</span>}
                    </p>
                    <p className={styles.doux}>
                      Créée le {enDate(passkey.creeeLe)}{passkey.utiliseeLe && `, dernière connexion le ${enDate(passkey.utiliseeLe)}`}
                    </p>
                  </div>
                  {confirme && ouverte?.id !== passkey.id && (
                    <div className={styles.boutons}>
                      <Bouton discret disabled={occupe} onClick={() => setOuverte({ id: passkey.id, pour: 'renommer' })}>Renommer</Bouton>
                      {!passkey.actuelle && (
                        <Bouton discret disabled={occupe} onClick={() => setOuverte({ id: passkey.id, pour: 'supprimer' })}>Supprimer</Bouton>
                      )}
                    </div>
                  )}
                  {confirme && ouverte?.id === passkey.id && (
                    <div className={styles.boutons}>
                      <p className={styles.question}>
                        Elle n'ouvrira plus votre compte. Si vos codes de récupération étaient sur cet appareil, remplacez-les aussi.
                        {fermeraitPositions(passkeys, [passkey.id]) && (
                          <strong> C'est la seule qui ouvre vos positions : sans un code de récupération qui les ouvre aussi, leur historique sera perdu.</strong>
                        )}
                      </p>
                      <Bouton disabled={occupe} onClick={() => void modifier('modification', () => supprimerPasskey(passkey.id))}>Supprimer</Bouton>
                      <Bouton discret disabled={occupe} onClick={() => setOuverte(undefined)}>Garder</Bouton>
                    </div>
                  )}
                </>
              )}
            </li>
          ))}
        </ul>
        {confirme && (
          <div className={styles.boutons}>
            <Bouton disabled={occupe} onClick={() => void modifier('ajout', (a) => demanderPasskey('ajout', a))}>Ajouter une passkey</Bouton>
          </div>
        )}
      </Panneau>

      <Panneau titre="Codes de récupération" precision={codesRestants > 0 && `${codesRestants} encore valable${codesRestants > 1 ? 's' : ''}`}>
        <p className={styles.doux}>
          {codesRestants === 0 && 'Vous n\'avez aucun code : si vous perdez vos passkeys, vous perdez votre compte et l\'historique de vos positions.'}
          {codesAnciens && `Vos codes rouvrent votre compte, mais pas l'historique de vos positions.${positions === 'protegees' ? ' Remplacez-les.' : ''}`}
          {codesBons && 'Un code rouvre votre compte si vous perdez vos passkeys. En créer de nouveaux annule les précédents.'}
          {codesRestants > 0 && !codesAnciens && !codesGardes && 'Vous n\'avez pas confirmé avoir mis vos derniers codes en lieu sûr. Dans le doute, remplacez-les : les précédents ne marchent plus.'}
        </p>
        {compte.codeUtiliseLe && (
          <p>
            Un code a servi pour la dernière fois le {enDateEtHeure(compte.codeUtiliseLe)}. Si ce n'était pas vous, supprimez les
            passkeys que vous ne reconnaissez pas, puis remplacez vos codes.
          </p>
        )}
        {confirme && chiffrees && !transmissible && (
          <p>
            {codesSansPositions
              ? 'De nouveaux codes rouvriraient votre compte, mais pas vos positions. Pour qu\'ils les ouvrent aussi, ouvrez-les d\'abord, plus haut.'
              : 'Si vous avez encore vos codes, ouvrez d\'abord vos positions, plus haut : sinon, les nouveaux rouvriront votre compte, mais pas vos positions.'}
          </p>
        )}
        {confirme && (
          <div className={styles.boutons}>
            <Bouton discret={codesBons || (chiffrees && !transmissible)} disabled={occupe} onClick={() => void modifier('modification', async () => onCodes(await creerCodes()))}>
              {codesRestants > 0 ? 'Remplacer mes codes' : 'Créer mes codes'}
            </Bouton>
          </div>
        )}
      </Panneau>

      <Export compte={identifiant} onChange={actualiser} />

      <Depart titre="Supprimer mon compte" resume="Efface votre compte Rétro et toutes ses données. Votre compte My Renault n'est pas supprimé."
        action="Tout supprimer définitivement" compte={compte.identifiant} sessions={renault === 'active' || renault === 'a_valider'}
        agir={supprimerCompte} onEchec={reessayer}
        // Recharger la page efface aussi les données gardées en mémoire
        onFini={() => { location.hash = 'supprime'; location.reload() }}>
        <p><strong>Vous perdrez, sans retour possible :</strong></p>
        <ul className={styles.explications}>
          <li>l'historique de vos voitures : kilométrage, positions et trajets ;</li>
          <li>vos passkeys et vos codes de récupération, qui n'ouvriront plus rien ;</li>
          <li>l'accès à votre compte My Renault enregistré par Rétro.</li>
        </ul>
        <p>Pour en garder une copie, commencez par « Télécharger mes données », plus haut.</p>
        <p className={styles.doux}>
          Rétro ne fait pas encore de sauvegarde. Si la personne qui l'héberge sauvegarde elle-même son ordinateur, vos données
          y restent jusqu'à ce que cette sauvegarde soit effacée.
        </p>
      </Depart>
    </main>
  )
}

function Renommer({ passkey, occupe, onNom, onAnnuler }: {
  passkey: Passkey; occupe: boolean; onNom: (nom: string) => void; onAnnuler: () => void
}) {
  const [nom, setNom] = useState(passkey.nom)
  function valider(evenement: FormEvent) {
    evenement.preventDefault()
    onNom(nom)
  }
  return (
    <form className={styles.renommer} onSubmit={valider}>
      <input aria-label="Nom de la passkey" value={nom} onChange={(e) => setNom(e.target.value)} required maxLength={50} autoFocus />
      <div className={styles.boutons}>
        <Bouton type="submit" disabled={occupe || !nom.trim()}>Enregistrer</Bouton>
        <Bouton discret onClick={onAnnuler}>Annuler</Bouton>
      </div>
    </form>
  )
}
