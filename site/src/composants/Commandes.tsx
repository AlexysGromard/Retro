import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { expliquer } from '../donnees/acces'
import { commander, lireCommandes, secondesRestantes, type Resultat } from '../donnees/commandes'
import type { Commande } from '../donnees/types'
import { useActualisation } from '../donnees/useActualisation'
import styles from './Commandes.module.css'

const COMMANDES: Record<Commande, { nom: string; question: string; confirmer: string; icone: string }> = {
  phares: {
    nom: 'Appel de phares',
    question: 'Faire clignoter les phares ?',
    confirmer: 'Clignoter',
    icone: 'M13 5c4.5 0 8 3 8 7s-3.5 7-8 7c-1.5-2-2-4.3-2-7s.5-5 2-7ZM8 7.5 3 6.5M8 10.5H3M8 13.5H3M8 16.5l-5 1',
  },
  klaxon: {
    nom: 'Klaxon',
    question: 'Faire klaxonner la voiture ?',
    confirmer: 'Klaxonner',
    icone: 'M4 10v4h3l5 4V6l-5 4H4ZM16 9.5c1 1.5 1 3.5 0 5M19 7c2.3 3 2.3 7 0 10',
  },
}

/** Une commande acceptée par Renault n'est pas forcément déjà arrivée à la voiture */
const MESSAGES: Record<Resultat, string> = {
  envoyee: 'La voiture peut mettre quelques secondes à réagir.',
  refusee: 'Renault a refusé la commande. La voiture ne l\'a pas reçue.',
  indisponible: 'Renault ne permet pas cette commande sur cette voiture.',
  sans_reponse: 'Pas de réponse. La voiture a peut-être reçu la commande : ne recommencez que si rien ne se passe.',
  non_envoyee: 'La commande n\'est pas partie : Rétro n\'a pas pu joindre Renault. Vous pouvez réessayer.',
}

/** Un double clic sur une commande ne doit pas la confirmer */
const DOUBLE_CLIC_MS = 500

/** Appel de phares et klaxon, avec une confirmation avant l'envoi (EF-33) et le résultat affiché ensuite (EF-35). */
export function Commandes({ vehiculeId, onEnvoyee }: { vehiculeId: number; onEnvoyee: (commande: Commande) => void }) {
  const { donnees: etat, reessayer: relire } = useActualisation(vehiculeId, lireCommandes)
  const [confirmation, setConfirmation] = useState<Commande | null>(null)
  const [envoi, setEnvoi] = useState<Commande | null>(null)
  const [message, setMessage] = useState<{ texte: string; ok: boolean } | null>(null)
  const attente = useAttente(etat?.libreLe ?? 0)
  const boutons = useRef<Partial<Record<Commande, HTMLButtonElement | null>>>({})
  const focusApres = useRef<Commande | null>(null)
  const ouverteLe = useRef(0)

  // La confirmation remplace les boutons : quand elle se ferme, le focus revient sur le bouton de la commande
  useEffect(() => {
    if (confirmation || !focusApres.current) return
    boutons.current[focusApres.current]?.focus()
    focusApres.current = null
  }, [confirmation])

  // « Envoyé » n'a de sens que sur le moment ; un échec, lui, reste affiché
  useEffect(() => {
    if (!message?.ok) return
    const minuteur = setTimeout(() => setMessage(null), 15_000)
    return () => clearTimeout(minuteur)
  }, [message])

  // Les boutons bloqués restent focalisables (aria-disabled) : avec disabled, le focus serait perdu
  const bloque = envoi !== null || attente > 0

  function demander(commande: Commande) {
    if (bloque) return
    ouverteLe.current = performance.now()
    setMessage(null)
    setConfirmation(commande)
  }

  function fermer() {
    focusApres.current = confirmation
    setConfirmation(null)
  }

  async function confirmer(commande: Commande) {
    if (performance.now() - ouverteLe.current < DOUBLE_CLIC_MS) return
    fermer()
    setEnvoi(commande)
    try {
      const resultat = await commander(vehiculeId, commande)
      const ok = resultat === 'envoyee'
      setMessage({ texte: ok ? `${COMMANDES[commande].nom} envoyé. ${MESSAGES.envoyee}` : MESSAGES[resultat], ok })
      if (ok) onEnvoyee(commande)
    } catch (e) {
      setMessage({ texte: expliquer(e, 'modification'), ok: false })
    }
    setEnvoi(null)
    relire()
  }

  if (!etat?.possibles.length && !message && !envoi) return null
  return (
    <section aria-label="Commandes à distance" className={styles.commandes}>
      {confirmation ? (
        <div role="group" aria-label={COMMANDES[confirmation].question} className={styles.confirmation}
          onKeyDown={(e) => e.key === 'Escape' && fermer()}>
          <p className={styles.question}>{COMMANDES[confirmation].question}</p>
          <div className={styles.choix}>
            <button type="button" autoFocus className={styles.non} onClick={fermer}>Annuler</button>
            <button type="button" className={styles.oui} onClick={() => void confirmer(confirmation)}>
              {COMMANDES[confirmation].confirmer}
            </button>
          </div>
        </div>
      ) : (
        <div className={styles.boutons}>
          {etat?.possibles.map((id) => (
            <button key={id} ref={(b) => { boutons.current[id] = b }} type="button" className={styles.bouton}
              aria-disabled={bloque} aria-describedby={attente && !envoi ? 'attente-commande' : undefined} onClick={() => demander(id)}>
              <svg aria-hidden="true" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor"
                strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d={COMMANDES[id].icone} /></svg>
              {envoi === id ? 'Envoi…' : COMMANDES[id].nom}
            </button>
          ))}
        </div>
      )}

      <p role="status" className={message && !message.ok ? styles.erreur : styles.statut}>{message?.texte}</p>
      {/* Hors du message ci-dessus : un lecteur d'écran lirait chaque seconde */}
      {attente > 0 && !envoi && <p id="attente-commande" className={styles.attente}>Prochaine commande possible dans {attente} s</p>}
    </section>
  )
}

/** Secondes restantes, mises à jour jusqu'à zéro. */
function useAttente(libreLe: number) {
  const [maintenant, setMaintenant] = useState(() => Date.now())
  // Avant l'affichage : une heure ancienne ferait apparaître un instant une attente trop longue
  useLayoutEffect(() => {
    const actualiser = () => {
      setMaintenant(Date.now())
      if (Date.now() >= libreLe) clearInterval(minuteur)
    }
    const minuteur = setInterval(actualiser, 1000)
    actualiser()
    return () => clearInterval(minuteur)
  }, [libreLe])
  return Math.min(secondesRestantes(libreLe, maintenant), 60)
}
