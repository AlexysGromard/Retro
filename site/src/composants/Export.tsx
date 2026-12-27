import { useEffect, useRef, useState } from 'react'
import { confirmer } from '../donnees/acces'
import { ecrireFichiers, preparerExport, type Fichiers } from '../donnees/export'
import { telecharger } from '../donnees/telecharger'
import { useDemande } from '../donnees/useDemande'
import { nombre } from '../format'
import styles from '../pages/Compte.module.css'
import { Bouton } from './Bouton'
import { Panneau } from './Panneau'

/** Les fichiers contiennent toutes les positions : passé ce temps, il faut redonner sa passkey */
const DUREE_MS = 5 * 60_000

interface Pret { compte: string; expireLe: number; jour: string; fichiers: Fichiers; releves: number; fermees: number }

/** Relevés et trajets à garder ou à ouvrir ailleurs (EF-46). Redemande toujours la passkey. */
export function Export({ compte, onChange }: { compte: string; onChange: () => void }) {
  const { enCours, erreur, lancer, annuler } = useDemande()
  const [lus, setLus] = useState(0)
  const [pret, setPret] = useState<Pret>()
  const [refuse, setRefuse] = useState(false)
  const occupe = enCours !== undefined
  // La passkey a pu ouvrir un autre compte depuis
  const actuel = pret?.compte === compte ? pret : undefined

  // Quitter la page arrête la lecture
  const arreter = useRef(annuler)
  useEffect(() => { arreter.current = annuler })
  useEffect(() => () => arreter.current(), [])

  useEffect(() => {
    if (!pret) return
    const minuteur = setTimeout(() => setPret(undefined), DUREE_MS)
    return () => clearTimeout(minuteur)
  }, [pret])

  async function preparer() {
    setRefuse(false)
    setPret(undefined)
    setLus(0)
    const confirme = await lancer('connexion', confirmer)
    onChange()
    if (!confirme) return
    await lancer('modification', async (annulation) => {
      const creeLe = new Date()
      const { voitures, fermees } = await preparerExport(compte, annulation, setLus)
      const fichiers = await ecrireFichiers(voitures, creeLe)
      if (annulation.aborted) return
      const releves = voitures.reduce((total, v) => total + v.releves.length, 0)
      setPret({ compte, expireLe: Date.now() + DUREE_MS, jour: creeLe.toLocaleDateString('sv-SE'), fichiers, releves, fermees })
    })
  }

  async function donner({ expireLe, fichiers, jour }: Pret, fichier: keyof Fichiers, nom: string) {
    // La minuterie s'arrête pendant la veille de l'ordinateur
    if (Date.now() > expireLe) setPret(undefined)
    else setRefuse(!await telecharger(fichiers[fichier], `retro-${nom}-${jour}.${fichier === 'json' ? 'json' : 'csv'}`))
  }
  const bouton = (texte: string, fichier: keyof Fichiers, nom: string) => actuel && (
    <Bouton discret onClick={() => void donner(actuel, fichier, nom)}>{texte}</Bouton>
  )

  return (
    <Panneau titre="Télécharger mes données">
      <p className={styles.doux}>
        Les relevés et les trajets de toutes vos voitures, pour les garder ou les ouvrir dans un tableur. Les fichiers sont créés
        dans votre navigateur, car Rétro ne peut pas lire vos positions.
      </p>
      <p role="status">
        {enCours === 'modification' && 'Préparation de vos fichiers…'}
        {actuel && (actuel.releves ? `Vos fichiers sont prêts : ${nombre(actuel.releves)} relevé${actuel.releves > 1 ? 's' : ''}.` : 'Rétro n\'a encore aucun relevé à vous donner.')}
      </p>
      {enCours === 'modification' && lus > 0 && <p className={styles.doux}>{nombre(lus)} relevé{lus > 1 && 's'} lu{lus > 1 && 's'}</p>}
      {actuel && actuel.fermees > 0 && (
        <p><strong>
          {actuel.fermees > 1 ? `${nombre(actuel.fermees)} positions n'ont pas pu être ouvertes et manquent` : 'Une position n\'a pas pu être ouverte et manque'} dans
          ces fichiers, avec les trajets qui en dépendent. Ouvrez d'abord vos positions, plus haut, puis recommencez.
        </strong></p>
      )}
      <div className={styles.boutons}>
        {actuel && actuel.releves > 0 && <>
          {bouton('Relevés (tableur)', 'releves', 'releves')}
          {bouton('Trajets (tableur)', 'trajets', 'trajets')}
          {bouton('Tout (JSON)', 'json', 'donnees')}
        </>}
        {(!actuel?.releves || actuel.fermees > 0) && (
          <Bouton discret disabled={occupe} onClick={() => void preparer()}>
            {enCours === 'connexion' ? 'En attente de votre appareil…' : occupe ? 'Patientez…' : actuel ? 'Recommencer' : 'Préparer mes fichiers'}
          </Bouton>
        )}
        {occupe && <Bouton discret onClick={annuler}>Annuler</Bouton>}
      </div>
      {actuel && actuel.releves > 0 && (
        <p className={styles.doux}>
          Ces fichiers ne sont pas chiffrés : ils montrent où vous habitez et vos habitudes. Rangez-les en lieu sûr.
          Passé la durée de conservation, un relevé n'a plus d'heure : il est noté à midi (UTC).
        </p>
      )}
      <p role="alert" className={styles.erreur}>{erreur ?? (refuse && 'Le fichier n\'a pas pu être enregistré. Réessayez, ou ouvrez Rétro dans Safari.')}</p>
    </Panneau>
  )
}
