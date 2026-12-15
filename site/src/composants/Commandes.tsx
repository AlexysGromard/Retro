import { useEffect, useRef, useState } from 'react'
import type { Commande } from '../donnees/types'
import styles from './Commandes.module.css'

const COMMANDES: Record<Commande, { nom: string; question: string; confirmer: string; envoyee: string; icone: string }> = {
  phares: {
    nom: 'Appel de phares',
    question: 'Faire clignoter les phares ?',
    confirmer: 'Clignoter',
    envoyee: 'Appel de phares envoyé',
    icone: 'M13 5c4.5 0 8 3 8 7s-3.5 7-8 7c-1.5-2-2-4.3-2-7s.5-5 2-7ZM8 7.5 3 6.5M8 10.5H3M8 13.5H3M8 16.5l-5 1',
  },
  klaxon: {
    nom: 'Klaxon',
    question: 'Faire klaxonner la voiture ?',
    confirmer: 'Klaxonner',
    envoyee: 'Klaxon envoyé',
    icone: 'M4 10v4h3l5 4V6l-5 4H4ZM16 9.5c1 1.5 1 3.5 0 5M19 7c2.3 3 2.3 7 0 10',
  },
}

const IDS = Object.keys(COMMANDES) as Commande[]

/** Appel de phares et klaxon, avec une confirmation avant l'envoi (EF-33) et le résultat affiché ensuite (EF-35). */
export function Commandes({ envoyer, onEnvoyee }: {
  envoyer: (commande: Commande) => Promise<boolean>
  onEnvoyee: (commande: Commande) => void
}) {
  const [confirmation, setConfirmation] = useState<Commande | null>(null)
  const [envoi, setEnvoi] = useState<Commande | null>(null)
  const [resultat, setResultat] = useState<{ commande: Commande; ok: boolean } | null>(null)
  const boutons = useRef<Partial<Record<Commande, HTMLButtonElement | null>>>({})
  const focusApres = useRef<Commande | null>(null)

  // La confirmation remplace les boutons : quand elle se ferme, le focus revient sur le bouton de la commande
  useEffect(() => {
    if (confirmation || !focusApres.current) return
    boutons.current[focusApres.current]?.focus()
    focusApres.current = null
  }, [confirmation])

  // Le message de réussite disparaît après quelques secondes, celui d'échec reste affiché
  useEffect(() => {
    if (!resultat?.ok) return
    const minuteur = setTimeout(() => setResultat(null), 4000)
    return () => clearTimeout(minuteur)
  }, [resultat])

  // Pendant l'envoi, les boutons restent focalisables (aria-disabled) : avec disabled, le focus serait perdu
  function demander(commande: Commande) {
    if (envoi) return
    setResultat(null)
    setConfirmation(commande)
  }

  function fermer() {
    focusApres.current = confirmation
    setConfirmation(null)
  }

  async function confirmer(commande: Commande) {
    fermer()
    setEnvoi(commande)
    const ok = await envoyer(commande).catch(() => false)
    setEnvoi(null)
    setResultat({ commande, ok })
    if (ok) onEnvoyee(commande)
  }

  return (
    <section aria-label="Commandes à distance">
      {confirmation ? (
        <div role="group" aria-label={COMMANDES[confirmation].question} className={styles.confirmation}
          onKeyDown={(e) => e.key === 'Escape' && fermer()}>
          <p className={styles.question}>{COMMANDES[confirmation].question}</p>
          <div className={styles.choix}>
            <button type="button" className={styles.non} onClick={fermer}>Annuler</button>
            <button type="button" autoFocus className={styles.oui} onClick={() => void confirmer(confirmation)}>
              {COMMANDES[confirmation].confirmer}
            </button>
          </div>
        </div>
      ) : (
        <div className={styles.boutons}>
          {IDS.map((id) => (
            <button key={id} ref={(b) => { boutons.current[id] = b }} type="button" className={styles.bouton}
              aria-disabled={envoi !== null} onClick={() => demander(id)}>
              <svg aria-hidden="true" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor"
                strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d={COMMANDES[id].icone} /></svg>
              {envoi === id ? 'Envoi…' : COMMANDES[id].nom}
            </button>
          ))}
        </div>
      )}

      <p role="status" className={resultat && !resultat.ok ? styles.erreur : styles.statut}>
        {resultat && (resultat.ok ? COMMANDES[resultat.commande].envoyee : "La commande n'a pas pu être envoyée. Réessayez.")}
      </p>
    </section>
  )
}
