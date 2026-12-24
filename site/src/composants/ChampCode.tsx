import styles from './ChampCode.module.css'

/** Saisie d'un code de récupération. L'erreur est affichée par la page, dans l'élément « erreur ». */
export function ChampCode({ saisie, onSaisie, occupe, incomplet, erreur, autoFocus }: {
  saisie: string; onSaisie: (saisie: string) => void; occupe: boolean; incomplet: boolean
  /** Identifiant de l'élément qui explique l'erreur */
  erreur: string
  autoFocus?: boolean
}) {
  return (
    <>
      <label className={styles.etiquette} htmlFor="code">Code de récupération</label>
      {/* Sans correction : certains navigateurs envoient le texte à un service en ligne pour le vérifier */}
      <input id="code" className={styles.champ} value={saisie} onChange={(e) => onSaisie(e.target.value)} disabled={occupe}
        placeholder="XXXXX-XXXXX-XXXXX-XXXXX-XXXXX" autoComplete="off" autoCapitalize="characters" autoCorrect="off" spellCheck={false}
        aria-invalid={incomplet} aria-describedby={erreur} autoFocus={autoFocus} />
    </>
  )
}
