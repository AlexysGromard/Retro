import { useState } from 'react'
import { fermeraitPositions, type Compte } from '../donnees/acces'
import { enDate, enDateEtHeure } from '../format'
import styles from '../pages/Compte.module.css'
import { Bouton } from './Bouton'
import { Panneau } from './Panneau'

/**
 * Après une récupération, fait le tri des passkeys : un appareil perdu ou volé ouvrirait encore le compte.
 * Reste affiché tant que l'utilisateur n'a pas répondu, sur tous ses appareils : un voleur a peut-être utilisé le code.
 */
export function Verification({ compte: { passkeys, confirme }, occupe, onVerifier }: {
  compte: Compte; occupe: boolean; onVerifier: (perdues: number[]) => void
}) {
  const [cochees, setCochees] = useState<number[]>([])
  const autres = passkeys.filter((p) => !p.actuelle)
  // Une passkey cochée a pu être supprimée entre-temps, plus bas ou dans un autre onglet
  const perdues = cochees.filter((id) => autres.some((p) => p.id === id))
  const nouvelle = passkeys.find((p) => p.parCode)
  const cocher = (id: number, oui: boolean) => setCochees(oui ? [...perdues, id] : perdues.filter((autre) => autre !== id))

  return (
    <Panneau titre="Avez-vous encore toutes vos passkeys ?">
      <p>
        {nouvelle && `Un code de récupération a rouvert votre compte le ${enDateEtHeure(nouvelle.creeeLe)}. `}
        Un appareil perdu ou volé peut encore l'ouvrir. Cochez les passkeys que vous n'avez plus ou que vous ne reconnaissez
        pas.
      </p>
      {nouvelle && !nouvelle.actuelle && (
        <p className={styles.alerte}>
          <strong>Ce n'était pas vous ?</strong> Cochez « {nouvelle.nom} », ajoutée avec ce code, puis remplacez vos codes, plus bas.
        </p>
      )}
      <div className={styles.saisie}>
        {autres.map((p) => (
          <label key={p.id} className={styles.choix}>
            <input type="checkbox" checked={perdues.includes(p.id)} disabled={!confirme || occupe} onChange={(e) => cocher(p.id, e.target.checked)} />
            <span>
              {p.nom}
              <small className={styles.doux}>
                {p.parCode ? 'Ajoutée avec le code' : 'Créée'} le {enDate(p.creeeLe)}{p.utiliseeLe && `, dernière connexion le ${enDate(p.utiliseeLe)}`}
              </small>
            </span>
          </label>
        ))}
        {perdues.length > 0 && (
          <p>
            {perdues.length > 1 ? 'Elles n\'ouvriront plus' : 'Elle n\'ouvrira plus'} votre compte, et vos autres appareils seront déconnectés.
            Si vos codes de récupération étaient sur un appareil perdu, remplacez-les aussi, plus bas.
            {fermeraitPositions(passkeys, perdues) && (
              <strong> Aucune autre passkey n'ouvre vos positions : sans un code de récupération qui les ouvre aussi, leur historique sera perdu.</strong>
            )}
          </p>
        )}
        {!confirme && <p className={styles.doux}>Pour répondre, confirmez d'abord avec votre passkey, plus haut.</p>}
        <div className={styles.boutons}>
          <Bouton disabled={!confirme || occupe || perdues.length === 0} onClick={() => onVerifier(perdues)}>
            {perdues.length > 1 ? `Supprimer ${perdues.length} passkeys` : 'Supprimer la passkey cochée'}
          </Bouton>
          <Bouton discret disabled={!confirme || occupe || perdues.length > 0} onClick={() => onVerifier([])}>Je les ai toutes</Bouton>
        </div>
      </div>
    </Panneau>
  )
}
