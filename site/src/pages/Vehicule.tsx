import { useEffect, useState } from 'react'
import { ApiMuette } from '../composants/ApiMuette'
import { Carburant } from '../composants/Carburant'
import { CartePosition } from '../composants/CartePosition'
import { GraphiqueDistances } from '../composants/GraphiqueDistances'
import { GraphiqueKilometrage } from '../composants/GraphiqueKilometrage'
import { Heros } from '../composants/Heros'
import { Message } from '../composants/Message'
import { chargerFiche, chargerVehicules, type Fiche } from '../donnees/api'
import type { Protection, StatutRenault } from '../donnees/acces'
import { A_VALIDER } from '../donnees/renault'
import { useActualisation } from '../donnees/useActualisation'
import styles from './Vehicule.module.css'

const sansReleve = (fiche: Fiche) => fiche.etat === null

/** Écran principal : la voiture choisie, sa position et son kilométrage. */
export function Vehicule({ renault, positions }: { renault: StatutRenault | null; positions: Protection | null }) {
  const maintenant = useMaintenant()
  const [choisi, setChoisi] = useState<number | null>(null)
  const liste = useActualisation('vehicules', chargerVehicules)
  // L'API place les voitures connectées en premier
  const vehicule = liste.donnees?.find((v) => v.id === choisi) ?? liste.donnees?.[0]
  const { donnees: fiche, erreur, reessayer } = useActualisation(vehicule?.connecte ? vehicule.id : null, chargerFiche, sansReleve)

  if (!vehicule) {
    return (
      <main className={styles.seul}>
        {liste.erreur && <ApiMuette onReessayer={liste.reessayer} />}
        {liste.donnees && !liste.erreur && (
          renault === 'active'
            ? <Message titre="Choisissez votre voiture" lien={{ href: '#my-renault', texte: 'Choisir ma voiture' }}>
                Votre compte My Renault est connecté. Il reste à dire quelles voitures suivre.
              </Message>
            : renault === 'a_valider' ? <Message titre="Renault attend quelque chose de vous">{A_VALIDER}</Message>
            : <Message titre="Connectez votre voiture" lien={{ href: '#my-renault', texte: 'Connecter ma voiture' }}>
                Il vous faut le compte de l'application My Renault, avec votre voiture déjà ajoutée. Rétro relèvera ensuite son
                kilométrage et sa position.
              </Message>
        )}
        {!liste.donnees && !liste.erreur && <p role="status" className={styles.chargement}>Chargement…</p>}
      </main>
    )
  }

  const etat = fiche?.etat
  return (
    <main className={styles.page}>
      <Interruption renault={renault} />
      {(fiche || !vehicule.connecte) && (erreur || liste.erreur) && (
        <p role="status" className={styles.coupure}>Rétro ne répond plus. L'écran affiche les dernières données reçues.</p>
      )}
      <Heros vehicules={liste.donnees ?? []} vehicule={vehicule} onChoisir={setChoisi}
        etat={etat} erreur={!fiche && erreur} maintenant={maintenant} />
      <div className={styles.contenu}>
        {!fiche && erreur && <ApiMuette niveau="h2" onReessayer={reessayer} />}
        {etat && <CartePosition key={vehicule.id} vehiculeId={vehicule.id} etat={etat} fiche={fiche} maintenant={maintenant}
          absence={fiche.positionFermee ? 'fermee' : positions === 'sans_cle' ? 'sans_cle' : 'non_transmise'} />}
        {etat && (
          <div className={styles.colonne}>
            {fiche.historique.length > 0 && (
              <>
                <GraphiqueDistances historique={fiche.historique} maintenant={maintenant} />
                <GraphiqueKilometrage historique={fiche.historique} />
              </>
            )}
            <Carburant key={vehicule.id} vehiculeId={vehicule.id} etat={etat} maintenant={maintenant} />
          </div>
        )}
      </div>
    </main>
  )
}

/** Dit pourquoi rien n'est plus relevé, et quoi faire (EF-04). */
function Interruption({ renault }: { renault: StatutRenault | null }) {
  if (renault === 'active') return null
  return (
    <p role="status" className={styles.coupure}>
      {renault === 'a_valider'
        ? `Renault attend quelque chose de vous. ${A_VALIDER}`
        : <>Les relevés sont arrêtés, votre historique est gardé. <a href="#my-renault">{renault ? 'Me reconnecter à My Renault' : 'Connecter mon compte My Renault'}</a></>}
    </p>
  )
}

/** L'heure actuelle, mise à jour chaque minute pour les « il y a X min » (ENF-21). */
function useMaintenant() {
  const [maintenant, setMaintenant] = useState(() => new Date())
  useEffect(() => {
    const intervalle = setInterval(() => setMaintenant(new Date()), 60_000)
    return () => clearInterval(intervalle)
  }, [])
  return maintenant
}
