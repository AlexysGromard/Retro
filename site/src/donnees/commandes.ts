// Appel de phares et klaxon (retro/commandes.py). Une commande agit sur une vraie voiture : elle n'est jamais envoyée deux fois.
import { ApiInjoignable, envoyer } from './acces'
import { lire } from './api'
import type { Commande } from './types'

/**
 * « non_envoyee » : rien n'est parti. « indisponible » : la voiture n'accepte pas cette commande.
 * « sans_reponse » : la voiture l'a peut-être reçue.
 */
export type Resultat = 'envoyee' | 'refusee' | 'indisponible' | 'sans_reponse' | 'non_envoyee'

interface CommandesApi {
  possibles: Commande[]
  /** Secondes avant de pouvoir en envoyer une autre */
  attente: number
  derniere: { numero: number; commande: Commande; resultat: Resultat | 'en_attente' } | null
}

export interface EtatCommandes {
  possibles: Commande[]
  /** À l'heure de cet appareil, pour un compte à rebours juste même si son horloge ne l'est pas */
  libreLe: number
}

const SUIVI_MS = 1000
/** Rétro donne toujours un résultat en moins d'une minute, même si Renault se tait */
const PATIENCE_MS = 70_000

const lireApi = (vehiculeId: number, signal: AbortSignal) => lire<CommandesApi>(`/vehicules/${vehiculeId}/commandes`, signal)

export async function lireCommandes(vehiculeId: number, signal: AbortSignal): Promise<EtatCommandes> {
  const { possibles, attente } = await lireApi(vehiculeId, signal)
  return { possibles, libreLe: Date.now() + attente * 1000 }
}

/** Secondes à attendre avant la prochaine commande, 0 si l'on peut en envoyer une. */
export const secondesRestantes = (libreLe: number, maintenant: number) => Math.max(Math.ceil((libreLe - maintenant) / 1000), 0)

/** Demande une commande, une seule fois, puis attend son résultat. Échoue si Rétro la refuse : rien n'est alors envoyé. */
export async function commander(vehiculeId: number, commande: Commande): Promise<Resultat> {
  let numero: number
  try {
    numero = (await (await envoyer('POST', `/vehicules/${vehiculeId}/commandes`, { commande })).json()).numero
  } catch (e) {
    // La demande est peut-être arrivée, et seule la réponse s'est perdue
    if (e instanceof ApiInjoignable) return 'sans_reponse'
    throw e
  }
  const fin = Date.now() + PATIENCE_MS
  while (Date.now() < fin) {
    await new Promise((suite) => setTimeout(suite, SUIVI_MS))
    const derniere = await lireApi(vehiculeId, AbortSignal.timeout(10_000)).then((etat) => etat.derniere, () => undefined)
    if (derniere === undefined) continue // Rétro ne répond pas : relire est sans risque, contrairement à renvoyer
    if (derniere?.numero !== numero) return 'sans_reponse'
    if (derniere.resultat !== 'en_attente') return derniere.resultat
  }
  return 'sans_reponse'
}
