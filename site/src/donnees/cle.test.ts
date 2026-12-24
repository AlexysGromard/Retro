import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  cleEnMemoire, cleGardee, creerCle, dechiffrer, fermerEnveloppe, garderCle, oublierCle, ouvrirEnveloppe, type Secret,
} from './cle'

// Valeurs calculées par le serveur, avec « cryptography » (Python) : retro.positions.chiffrer(clé, 7, 47.21837, -1.55362)
const SERVEUR = {
  publique: 'BPnr5GQUfMEC2SMk0JnZJ8GlDkLVegihFv_sCimBnYxlcLr30SiIkCpqDB1nrdEDEjyFmrab-OlDHJOEkw1Lfu4',
  position: 'BC2l3zFcK2vmUwBcZ5wIOcLlA-R_tBW6-SVek_cqnVbTCV9SAWBH55uyQO96LwNTClRFpYv8x4XTjiikrd5_EJFoR8KzCj3Z5vZqvP2UnGrj5v5cyM249fClf6gbqUT4kg',
  enveloppe: 'AAAAAAAAAAAAAAAAhgDCtcexa5wfB4hymjheIDxipl5B_U6RieR_2nEOprIeErs5H0TGA3GBjSwdBIh2rHOgIGjjPwUSqSlPkAXk0JigvVjaJEOJilD_sb1XF32SHZl0IALYsJqeG1ZKNeRldOng7XByC6RfX4WfeLpgDLI',
}
const code = (texte: string): Secret => ({ usage: 'code', valeur: new TextEncoder().encode(texte) })
const CODE = code('0123456789ABCDEFGHJKMNPQR')

afterEach(async () => {
  vi.useRealTimers()
  await oublierCle()
})

describe('enveloppes', () => {
  it('rend la même clé avec le même secret', async () => {
    const cle = await creerCle()
    const enveloppe = await fermerEnveloppe(cle, CODE)
    expect(enveloppe).toHaveLength(167) // taille vérifiée par le serveur
    expect(await ouvrirEnveloppe(enveloppe, cle.publique, CODE)).toEqual(cle)
    expect(await fermerEnveloppe(cle, CODE)).not.toBe(enveloppe)
  })

  it('reste fermée avec un autre secret, un autre usage ou une autre clé annoncée', async () => {
    const cle = await creerCle(), autre = await creerCle()
    const enveloppe = await fermerEnveloppe(cle, CODE)
    await expect(ouvrirEnveloppe(enveloppe, cle.publique, code('0123456789ABCDEFGHJKMNPQS'))).rejects.toThrow()
    await expect(ouvrirEnveloppe(enveloppe, cle.publique, { ...CODE, usage: 'passkey' })).rejects.toThrow()
    await expect(ouvrirEnveloppe(enveloppe, autre.publique, CODE)).rejects.toThrow()
  })
})

describe('dechiffrer', () => {
  it('lit une position chiffrée par le serveur, pour cette voiture seulement', async () => {
    await garderCle(await ouvrirEnveloppe(SERVEUR.enveloppe, SERVEUR.publique, CODE))
    const gardee = await cleGardee()
    expect(await dechiffrer(SERVEUR.position, 8, gardee!)).toBeNull()
    expect(await dechiffrer(SERVEUR.position, 7, gardee!)).toEqual([-1.55362, 47.21837])
    expect(await dechiffrer('illisible', 7, gardee!)).toBeNull()
  })

  it('ne lit rien avec la clé d\'un autre compte', async () => {
    await garderCle(await creerCle())
    expect(await dechiffrer(SERVEUR.position, 7, (await cleGardee())!)).toBeNull()
  })
})

describe('clé gardée', () => {
  it('ne peut pas être copiée, et ne permet de modifier le compte que cinq minutes', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    const cle = await creerCle()
    await garderCle(cle)
    const { paire } = (await cleGardee())!
    expect(paire.privateKey.extractable).toBe(false)
    expect(cleEnMemoire()).toBe(cle)
    vi.advanceTimersByTime(5 * 60_000)
    expect(cleEnMemoire()).toBeUndefined()
    expect(await cleGardee()).toBeDefined()
  })

  it("est oubliée à la fin de la session", async () => {
    await garderCle(await creerCle())
    await oublierCle()
    expect([cleEnMemoire(), await cleGardee()]).toEqual([undefined, undefined])
  })
})
