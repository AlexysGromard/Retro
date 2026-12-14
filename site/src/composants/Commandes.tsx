import { useEffect, useRef, useState } from 'react'
import type { Commande } from '../donnees/types'
import styles from './Commandes.module.css'

const COMMANDES: Record<Commande, { nom: string; aide: string; question: string; action: string; icone: string; envoyee: string }> = {
  phares: {
    nom: 'Appel de phares', aide: 'Repérer la voiture à vue', question: 'Faire clignoter les phares ?', action: 'Faire clignoter',
    icone: 'M20 9c9 0 17 5 17 13s-8 13-17 13c-3-4-4-8-4-13s1-9 4-13ZM10 13 3 11M9 19H2M9 25H2M10 31l-7 2', envoyee: 'Appel de phares envoyé.',
  },
  klaxon: {
    nom: 'Klaxonner', aide: "La repérer à l'oreille", question: 'Faire klaxonner la voiture ?', action: 'Klaxonner',
    icone: 'M5 18v8h7l14 9V9l-14 9H5ZM32 17c2 3 2 7 0 10M37 12c4 6 4 14 0 20', envoyee: 'Klaxon envoyé.',
  },
}

/**
 * Appel de phares et klaxon : confirmation avant l'envoi (EF-33), résultat affiché (EF-35)
 * et attente entre deux commandes (ENF-06).
 */
export function Commandes({ envoyer, delaiSecondes, onEnvoyee }: {
  envoyer: (commande: Commande) => Promise<boolean>
  delaiSecondes: number
  onEnvoyee: (commande: Commande) => void
}) {
  const [confirme, setConfirme] = useState<Commande | null>(null)
  const [envoi, setEnvoi] = useState<Commande | null>(null)
  const [resultat, setResultat] = useState<{ commande: Commande; ok: boolean } | null>(null)
  const [reste, setReste] = useState(0)
  const [son, setSon] = useState(true)
  const audio = useRef<AudioContext | null>(null)

  useEffect(() => {
    if (reste <= 0) return
    const minuteur = setTimeout(() => {
      setReste(reste - 1)
      if (reste === 1) setResultat(null)
    }, 1000)
    return () => clearTimeout(minuteur)
  }, [reste])

  useEffect(() => () => void audio.current?.close(), [])

  const occupe = envoi !== null || reste > 0

  async function confirmer(commande: Commande) {
    if (occupe) return
    // Le navigateur n'autorise le son que s'il est préparé pendant le clic
    if (commande === 'klaxon' && son) {
      try {
        audio.current ??= new AudioContext()
        void audio.current.resume()
      } catch {
        audio.current = null
      }
    }
    setConfirme(null)
    setResultat(null)
    setEnvoi(commande)
    const ok = await envoyer(commande).catch(() => false)
    setEnvoi(null)
    setResultat({ commande, ok })
    if (!ok) return
    setReste(delaiSecondes)
    onEnvoyee(commande)
    if (commande === 'klaxon' && son && audio.current) klaxonner(audio.current)
  }

  return (
    <section className={styles.commandes} aria-label="Commandes à distance">
      {(Object.keys(COMMANDES) as Commande[]).map((id) => {
        const c = COMMANDES[id]
        return confirme === id ? (
          <div key={id} role="group" aria-label={c.question} className={styles.confirmation}>
            <p className={styles.question}>{c.question}</p>
            <div className={styles.choix}>
              <button type="button" autoFocus className={styles.oui} onClick={() => void confirmer(id)}>{c.action}</button>
              <button type="button" className={styles.non} onClick={() => setConfirme(null)}>Annuler</button>
            </div>
          </div>
        ) : (
          <button key={id} type="button" className={styles.bouton} disabled={occupe}
            onClick={() => { setConfirme(id); setResultat(null) }}>
            <svg aria-hidden="true" width="48" height="48" viewBox="0 0 44 44" fill="none" stroke="currentColor"
              strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d={c.icone} /></svg>
            <span>
              <span className={styles.nom}>{c.nom}</span>
              <span className={styles.aide}>{envoi === id ? 'Envoi en cours…' : c.aide}</span>
            </span>
          </button>
        )
      })}
      <div role="status" className={styles.statut}>
        {resultat && (
          <p className={resultat.ok ? styles.message : styles.erreur}>
            {resultat.ok ? COMMANDES[resultat.commande].envoyee : "La commande n'a pas pu être envoyée. Réessayez."}
          </p>
        )}
        {reste > 0 && <p aria-hidden="true" className={styles.attente}>Prochaine commande dans {reste} s</p>}
      </div>
      <label className={styles.son}>
        <input type="checkbox" checked={son} onChange={(e) => setSon(e.target.checked)} />
        Son sur cet appareil
      </label>
    </section>
  )
}

/** Deux coups de klaxon synthétisés, en écho à la commande envoyée. */
function klaxonner(a: AudioContext) {
  const t = a.currentTime + 0.02, gain = a.createGain(), filtre = a.createBiquadFilter()
  filtre.type = 'lowpass'
  filtre.frequency.value = 2400
  filtre.connect(gain)
  gain.connect(a.destination)
  gain.gain.setValueAtTime(0, t)
  for (const d of [0, 0.32]) {
    gain.gain.setValueAtTime(0, t + d)
    gain.gain.linearRampToValueAtTime(0.07, t + d + 0.015)
    gain.gain.setValueAtTime(0.07, t + d + 0.2)
    gain.gain.linearRampToValueAtTime(0, t + d + 0.25)
  }
  for (const hz of [415, 523]) {
    const o = a.createOscillator()
    o.type = 'sawtooth'
    o.frequency.value = hz
    o.connect(filtre)
    o.start(t)
    o.stop(t + 0.7)
  }
}
