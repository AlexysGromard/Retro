import { useSyncExternalStore } from 'react'

/** Donnée par Chrome et Edge quand le site peut être installé. Safari et Firefox n'ont pas d'équivalent. */
interface Invitation extends Event { prompt: () => Promise<unknown> }

let invitation: Invitation | undefined
const abonnes = new Set<() => void>()
const changer = (nouvelle: Invitation | undefined) => {
  invitation = nouvelle
  for (const prevenir of abonnes) prevenir()
}

/** À appeler avant d'afficher le site : le navigateur n'envoie son invitation qu'une fois. */
export function preparerInstallation(): void {
  addEventListener('beforeinstallprompt', (evenement) => {
    evenement.preventDefault() // le navigateur ne la montre pas de lui-même : la page #installer le propose
    changer(evenement as Invitation)
  })
  addEventListener('appinstalled', () => changer(undefined))
  // Sert seulement la page « Pas de réseau ». Sans lui, tout le reste marche. Pas pendant le développement : il gênerait Vite.
  if (import.meta.env.PROD) navigator.serviceWorker?.register('/sw.js').catch(() => undefined)
}

/** De quoi ouvrir la fenêtre d'installation du navigateur, s'il la propose en ce moment. */
export function useInstaller(): (() => Promise<void>) | undefined {
  const actuelle = useSyncExternalStore((prevenir) => { abonnes.add(prevenir); return () => { abonnes.delete(prevenir) } }, () => invitation)
  return actuelle && (async () => {
    changer(undefined) // elle ne sert qu'une fois ; le navigateur en redonne une plus tard en cas de refus
    await actuelle.prompt()
  })
}

/** Vrai si Rétro est ouvert depuis l'écran d'accueil, sans les boutons du navigateur. */
export const installee = () => matchMedia('(display-mode: standalone)').matches || ('standalone' in navigator && navigator.standalone === true)

export type Appareil = 'iphone' | 'android' | 'ordinateur'

export function appareil({ userAgent, maxTouchPoints }: Pick<Navigator, 'userAgent' | 'maxTouchPoints'> = navigator): Appareil {
  // Un iPad se fait passer pour un Mac, mais aucun Mac n'a d'écran tactile
  if (/iPhone|iPad|iPod/.test(userAgent) || (userAgent.includes('Macintosh') && maxTouchPoints > 1)) return 'iphone'
  return userAgent.includes('Android') ? 'android' : 'ordinateur'
}
