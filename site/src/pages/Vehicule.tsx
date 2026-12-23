import { useEffect, useState } from 'react'
import { Carburant } from '../composants/Carburant'
import { CartePosition } from '../composants/CartePosition'
import { GraphiqueKilometrage } from '../composants/GraphiqueKilometrage'
import { Heros } from '../composants/Heros'
import { Message } from '../composants/Message'
import { chargerFiche, chargerVehicules } from '../donnees/api'
import { useActualisation } from '../donnees/useActualisation'
import styles from './Vehicule.module.css'

/** Écran principal : la voiture choisie, sa position et son kilométrage. */
export function Vehicule() {
  const maintenant = useMaintenant()
  const [choisi, setChoisi] = useState<number | null>(null)
  const liste = useActualisation('vehicules', chargerVehicules)
  // L'API place les voitures connectées en premier
  const vehicule = liste.donnees?.find((v) => v.id === choisi) ?? liste.donnees?.[0]
  const { donnees: fiche, erreur, reessayer } = useActualisation(vehicule?.connecte ? vehicule.id : null, chargerFiche)

  if (!vehicule) {
    return (
      <main className={styles.seul}>
        {liste.erreur === 'api' && <ApiMuette onReessayer={liste.reessayer} />}
        {liste.erreur === 'connexion' && (
          <Message titre="Connectez votre compte My Renault" onReessayer={liste.reessayer}>
            Dans un autre terminal, lancez <code>uv run python -m retro.connexion</code>, ou avec
            Docker <code>docker compose exec collecteur python -m retro.connexion</code>.
            Votre voiture apparaîtra ici toute seule.
          </Message>
        )}
        {liste.donnees && !liste.erreur && (
          <Message titre="Aucune voiture pour l'instant" onReessayer={liste.reessayer}>
            Elle apparaîtra ici après le premier relevé. Si rien ne vient, les messages de Rétro dans le terminal disent pourquoi.
          </Message>
        )}
        {!liste.donnees && !liste.erreur && <p role="status" className={styles.chargement}>Chargement…</p>}
      </main>
    )
  }

  const etat = fiche?.etat
  return (
    <main>
      {(fiche || !vehicule.connecte) && (erreur ?? liste.erreur) && (
        <p role="status" className={styles.coupure}>Rétro ne répond plus. L'écran affiche les dernières données reçues.</p>
      )}
      <Heros vehicules={liste.donnees ?? []} vehicule={vehicule} onChoisir={setChoisi}
        etat={etat} erreur={!fiche && erreur !== undefined} maintenant={maintenant} />
      <div className={styles.contenu}>
        {!fiche && erreur && <ApiMuette niveau="h2" onReessayer={reessayer} />}
        {etat && <CartePosition key={vehicule.id} etat={etat} trajets={fiche.trajets} gareeDepuis={fiche.gareeDepuis} maintenant={maintenant} />}
        {etat && (
          <div className={styles.colonne}>
            {fiche.historique.length > 0 && <GraphiqueKilometrage historique={fiche.historique} />}
            <Carburant etat={etat} />
          </div>
        )}
      </div>
    </main>
  )
}

function ApiMuette({ niveau, onReessayer }: { niveau?: 'h2'; onReessayer: () => void }) {
  return (
    <Message titre="Rétro ne répond pas" niveau={niveau} onReessayer={onReessayer}>
      Vérifiez qu'il est toujours lancé, avec <code>uv run python -m retro</code> ou <code>docker compose up -d</code>.
      L'écran se mettra à jour tout seul.
    </Message>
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
