import { readFileSync } from 'node:fs'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// Fichiers servis tels quels : ils ne passent pas par src/
const lire = (nom: string) => readFileSync(new URL(`public/${nom}`, import.meta.url))

/** Largeur et hauteur écrites dans une image PNG ou WebP étendu */
function dimensions(image: Buffer): string {
  if (image.toString('latin1', 1, 4) === 'PNG') return `${image.readUInt32BE(16)}x${image.readUInt32BE(20)}`
  return `${image.readUIntLE(24, 3) + 1}x${image.readUIntLE(27, 3) + 1}`
}

describe('manifeste', () => {
  const manifeste = JSON.parse(lire('application.webmanifest').toString())

  it('annonce des images qui existent, à la bonne taille', () => {
    const images = [...manifeste.icons, ...manifeste.screenshots, ...manifeste.shortcuts.flatMap((r: { icons: object[] }) => r.icons)]
    expect(images.map(({ src }) => dimensions(lire(src.slice(1))))).toEqual(images.map(({ sizes }) => sizes))
  })

  it("n'a que des raccourcis vers des pages, sans commande à la voiture", () => {
    expect(manifeste.shortcuts.map((r: { url: string }) => r.url)).toEqual(['/#derniers', '/#compte'])
  })
})

describe('service worker', () => {
  type Ecoute = (evenement: object) => void
  const ecoutes: Record<string, Ecoute> = {}
  const gardees = new Map<string, Response>()
  const reseau = vi.fn()

  beforeEach(() => {
    gardees.set('/hors-ligne.html', new Response('Pas de réseau')).set('/hors-ligne.css', new Response('style'))
    vi.stubGlobal('self', { addEventListener: (nom: string, ecoute: Ecoute) => { ecoutes[nom] = ecoute } })
    vi.stubGlobal('caches', { match: async (demande: string | Request) => gardees.get(typeof demande === 'string' ? demande : new URL(demande.url).pathname)?.clone() })
    vi.stubGlobal('fetch', reseau.mockReset())
    new Function(lire('sw.js').toString())()
  })
  afterEach(() => vi.unstubAllGlobals())

  /** Réponse donnée par le programme, ou undefined s'il laisse faire le navigateur */
  function demander(chemin: string, { mode = 'cors', method = 'GET', prechargee }: { mode?: string; method?: string; prechargee?: Promise<Response> } = {}) {
    let reponse: Promise<Response> | undefined
    ecoutes.fetch({ request: { url: `https://retro.exemple${chemin}`, mode, method }, preloadResponse: prechargee ?? Promise.resolve(), respondWith: (r: Promise<Response>) => { reponse = r } })
    return reponse
  }

  it.each(['/api/session', '/api/vehicules/1/releves', '/api/compte', '/carte/fond.pmtiles', '/assets/index.js', '/'])("ne touche pas à %s", (chemin) => {
    expect(demander(chemin)).toBeUndefined()
    expect(demander('/hors-ligne.css', { method: 'POST' })).toBeUndefined()
  })

  it('laisse passer la page du réseau, préchargée ou non', async () => {
    reseau.mockResolvedValue(new Response('site'))
    expect(await (await demander('/', { mode: 'navigate' })!).text()).toBe('site')
    expect(await (await demander('/', { mode: 'navigate', prechargee: Promise.resolve(new Response('préchargée')) })!).text()).toBe('préchargée')
  })

  it('sans réseau, montre la page qui le dit', async () => {
    reseau.mockRejectedValue(new TypeError('réseau'))
    expect(await (await demander('/', { mode: 'navigate' })!).text()).toBe('Pas de réseau')
    expect(await (await demander('/', { mode: 'navigate', prechargee: Promise.reject(new TypeError('réseau')) })!).text()).toBe('Pas de réseau')
    expect(await (await demander('/hors-ligne.css')!).text()).toBe('style')
  })
})
