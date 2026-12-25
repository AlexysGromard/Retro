import { useSyncExternalStore } from 'react'

/** Partie de l'adresse après « # », qui choisit la page ou la période : le bouton « précédent » du navigateur marche. */
export function useAncre() {
  return useSyncExternalStore((prevenir) => {
    addEventListener('hashchange', prevenir)
    return () => removeEventListener('hashchange', prevenir)
  }, () => location.hash)
}
