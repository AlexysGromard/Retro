import styles from './Choix.module.css'

/** Boutons côte à côte dont un seul est choisi. */
export function Choix<T extends string>({ nom, options, choisi, onChoisir }: {
  nom: string
  options: Record<T, string>
  choisi: T
  onChoisir: (option: T) => void
}) {
  return (
    <div role="group" aria-label={nom} className={styles.choix}>
      {(Object.keys(options) as T[]).map((o) => (
        <button key={o} type="button" aria-pressed={o === choisi} className={styles.option} onClick={() => onChoisir(o)}>
          {options[o]}
        </button>
      ))}
    </div>
  )
}
