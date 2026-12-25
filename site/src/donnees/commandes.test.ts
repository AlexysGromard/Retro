import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { expliquer } from './acces'
import { commander, lireCommandes, secondesRestantes } from './commandes'

beforeEach(() => { vi.useFakeTimers() })
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals() })

/** Répond à la demande, puis donne un état à chaque lecture. Le dernier se répète. */
function api(demande: () => Response, ...lectures: (object | null | 'panne')[]) {
  const appels: string[] = []
  vi.stubGlobal('fetch', async (adresse: string, options?: RequestInit) => {
    appels.push(`${options?.method ?? 'GET'} ${adresse} ${(options?.body as string) ?? ''}`.trim())
    if (options?.method === 'POST') return demande()
    const derniere = lectures.length > 1 ? lectures.shift() : lectures[0]
    if (derniere === 'panne') throw new TypeError('Failed to fetch')
    return Response.json({ possibles: ['phares'], attente: 42, derniere })
  })
  return appels
}
const acceptee = () => Response.json({ numero: 7 }, { status: 202 })
const etat = (resultat: string, numero = 7) => ({ numero, commande: 'phares', resultat })

async function resultat() {
  const attente = commander(3, 'phares')
  await vi.advanceTimersByTimeAsync(90_000)
  return attente
}

it('demande une seule fois, puis attend le résultat', async () => {
  const appels = api(acceptee, etat('en_attente'), 'panne', etat('en_attente'), etat('envoyee'))
  expect(await resultat()).toBe('envoyee')
  expect(appels).toEqual(['POST /api/vehicules/3/commandes {"commande":"phares"}', ...Array(4).fill('GET /api/vehicules/3/commandes')])
})

it.each(['refusee', 'indisponible', 'sans_reponse', 'non_envoyee'])('rend le résultat « %s »', async (attendu) => {
  api(acceptee, etat(attendu))
  expect(await resultat()).toBe(attendu)
})

it.each([
  ['la réponse à la demande se perd', () => { throw new TypeError('Failed to fetch') }, etat('envoyee')],
  ['le serveur tombe en panne', () => new Response('', { status: 502 }), etat('envoyee')],
  ['la réponse à la demande est coupée en route', () => new Response('{"num', { status: 202 }), etat('envoyee')],
  ['Rétro ne répond plus ensuite', acceptee, 'panne' as const],
  ['le résultat ne vient jamais', acceptee, etat('en_attente')],
  ['une autre commande a suivi', acceptee, etat('envoyee', 8)],
  ['la commande a disparu', acceptee, null],
])('ne renvoie rien et reste dans le doute quand %s', async (_cas, demande, lecture) => {
  const appels = api(demande, lecture)
  expect(await resultat()).toBe('sans_reponse')
  expect(appels.filter((a) => a.startsWith('POST'))).toHaveLength(1)
})

it('relit le résultat au réveil du téléphone', async () => {
  let reponse: (() => void) | undefined
  const lectures = vi.fn(async () => {
    if (lectures.mock.calls.length === 1) {
      await new Promise<void>((suite) => { reponse = suite }) // coupée par la veille
      throw new TypeError('Load failed')
    }
    return Response.json({ possibles: [], attente: 0, derniere: etat('envoyee') })
  })
  vi.stubGlobal('fetch', async (_adresse: string, options?: RequestInit) => (options?.method === 'POST' ? acceptee() : lectures()))
  const attente = commander(3, 'phares')
  await vi.advanceTimersByTimeAsync(1000)
  vi.setSystemTime(Date.now() + 120_000)
  reponse?.()
  await vi.advanceTimersByTimeAsync(5000)
  expect(await attente).toBe('envoyee')
})

it("montre le refus de Rétro, sans attendre de résultat", async () => {
  const appels = api(() => Response.json({ detail: 'Attendez 42 s.' }, { status: 429 }), etat('envoyee'))
  expect(expliquer(await commander(3, 'phares').catch((e: unknown) => e), 'modification')).toBe('Attendez 42 s.')
  expect(appels).toHaveLength(1)
})

it("compte à rebours avec l'horloge de l'appareil", async () => {
  api(acceptee, null)
  vi.setSystemTime(new Date('2001-01-01T00:00:00Z'))
  const { possibles, libreLe } = await lireCommandes(3, new AbortController().signal)
  expect(possibles).toEqual(['phares'])
  expect([0, 41_001, 42_000, 60_000].map((ms) => secondesRestantes(libreLe, Date.now() + ms))).toEqual([42, 1, 0, 0])
})

it("ne fait rien attendre quand aucune commande n'a été envoyée", async () => {
  vi.stubGlobal('fetch', async () => Response.json({ possibles: ['phares'], attente: 0, derniere: null }))
  const { libreLe } = await lireCommandes(3, new AbortController().signal)
  // Même comparé à une heure ancienne : l'affichage n'est plus rafraîchi une fois l'attente finie
  expect(secondesRestantes(libreLe, Date.now() - 60_000)).toBe(0)
})
