import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { seDeconnecter, supprimerCompte } from './acces'
import { ecouterDepart } from './onglets'

const pages = new EventTarget()

beforeEach(() => {
  vi.stubGlobal('addEventListener', pages.addEventListener.bind(pages))
  vi.stubGlobal('removeEventListener', pages.removeEventListener.bind(pages))
})
afterEach(() => { vi.unstubAllGlobals() })

const repondre = (statut: number) => vi.stubGlobal('fetch', async () => new Response(null, { status: statut }))
const revenir = (persisted: boolean) => pages.dispatchEvent(Object.assign(new Event('pageshow'), { persisted }))
const attendre = () => new Promise((fini) => setTimeout(fini, 50))

it("prévient les autres onglets, et pas le sien, d'une déconnexion ou d'une suppression du compte", async () => {
  repondre(204)
  for (const quitter of [seDeconnecter, () => supprimerCompte('retro-abc234', false)]) {
    const autre = new BroadcastChannel('retro-session'), recu = vi.fn(), ici = vi.fn()
    autre.onmessage = recu
    const arreter = ecouterDepart(ici)
    await quitter()
    await vi.waitFor(() => expect(recu).toHaveBeenCalledOnce())
    expect(ici).not.toHaveBeenCalled()
    arreter()
    autre.close()
  }
})

it("réagit à la déconnexion d'un autre onglet", async () => {
  const autre = new BroadcastChannel('retro-session'), partir = vi.fn(), arreter = ecouterDepart(partir)
  autre.postMessage('depart')
  await vi.waitFor(() => expect(partir).toHaveBeenCalledOnce())
  arreter()
  autre.close()
})

it('ne prévient personne si la session est restée ouverte', async () => {
  repondre(500)
  const autre = new BroadcastChannel('retro-session'), recu = vi.fn()
  autre.onmessage = recu
  await expect(seDeconnecter()).rejects.toThrow()
  await attendre()
  expect(recu).not.toHaveBeenCalled()
  autre.close()
})

it('cache aussi une page ressortie par le bouton « Précédent »', async () => {
  const partir = vi.fn(), arreter = ecouterDepart(partir)
  revenir(false)
  expect(partir).not.toHaveBeenCalled()
  revenir(true)
  expect(partir).toHaveBeenCalledOnce()
  arreter()
  revenir(true)
  expect(partir).toHaveBeenCalledOnce()
})
