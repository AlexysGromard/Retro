import { AEAD_AES_256_GCM, CipherSuite, KDF_HKDF_SHA256, KEM_DHKEM_P256_HKDF_SHA256 } from 'hpke'
import { enBase64, enOctets } from './cle'

const SUITE = new CipherSuite(KEM_DHKEM_P256_HKDF_SHA256, KDF_HKDF_SHA256, AEAD_AES_256_GCM)

/** Pour les tests : chiffre une position comme le serveur (retro/positions.py). */
export async function chiffrer(publique: string, vehiculeId: number, latitude: number, longitude: number) {
  const clair = new DataView(new ArrayBuffer(16))
  clair.setFloat64(0, latitude)
  clair.setFloat64(8, longitude)
  const cle = await SUITE.DeserializePublicKey(enOctets(publique))
  const { encapsulatedSecret, ciphertext } = await SUITE.Seal(cle, new Uint8Array(clair.buffer), {
    info: new TextEncoder().encode(`retro position v1 ${vehiculeId}`),
  })
  return enBase64(new Uint8Array([...encapsulatedSecret, ...ciphertext]))
}
