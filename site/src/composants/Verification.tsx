import { useState } from 'react'
import { fermeraitPositions, type Compte, type Passkey } from '../donnees/acces'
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
  // Le numéro d'une passkey supprimée peut être redonné à la suivante, qui ne doit pas apparaître déjà cochée
  const nommer = (p: Passkey) => `${p.id} ${p.creeeLe}`
  const [cochees, setCochees] = useState<string[]>([])
  const autres = passkeys.filter((p) => !p.actuelle)
  const perdues = autres.filter((p) => cochees.includes(nommer(p))).map((p) => p.id)
  const inconnues = autres.filter((p) => p.parCode)
  const cocher = (p: Passkey, oui: boolean) => setCochees(oui ? [...cochees, nommer(p)] : cochees.filter((autre) => autre !== nommer(p)))

  return (
    <Panneau titre="Avez-vous encore toutes vos passkeys ?">
      <p>
        Un code de récupération a rouvert votre compte. Un appareil perdu ou volé peut encore l'ouvrir. Cochez les
        passkeys que vous n'avez plus ou que vous ne reconnaissez pas.
      </p>
      {inconnues.length > 0 && (
        <p className={styles.alerte}>
          <strong>Un code a servi sans vous ?</strong> Cochez ce qu'il a ajouté : {inconnues.map((p) => `« ${p.nom} »`).join(', ')}. Puis
          remplacez vos codes, plus bas.
        </p>
      )}
      <div className={styles.saisie}>
        {autres.map((p) => (
          <label key={p.id} className={styles.choix}>
            <input type="checkbox" checked={perdues.includes(p.id)} disabled={!confirme || occupe} onChange={(e) => cocher(p, e.target.checked)} />
            <span>
              {p.nom}
              <small className={styles.doux}>
                {p.parCode ? `Ajoutée avec un code le ${enDateEtHeure(p.creeeLe)}` : `Créée le ${enDate(p.creeeLe)}`}
                {p.utiliseeLe && `, dernière connexion le ${enDate(p.utiliseeLe)}`}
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
