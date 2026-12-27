import { useState } from 'react'
import { Bouton } from '../composants/Bouton'
import { Panneau } from '../composants/Panneau'
import { garderCodes, type CodesCrees } from '../donnees/acces'
import { presenter } from '../donnees/codes'
import { creerPdf } from '../donnees/pdf'
import { telecharger } from '../donnees/telecharger'
import styles from './Compte.module.css'

/** Montre les codes de récupération, une seule fois : ils ne sont gardés nulle part (EF-48). */
export function Codes({ creation: { identifiant, codes, ouvrentPositions, garderAnciens }, onFini }: { creation: CodesCrees; onFini: () => void }) {
  const [refuse, setRefuse] = useState(false)
  const imprimer = async () => setRefuse(!await telecharger(feuille(identifiant, codes, ouvrentPositions, garderAnciens), `codes-${identifiant}.pdf`))
  // Après un échec, on continue : la page du compte dit que ces codes ne marchent peut-être plus
  const terminer = () => garderCodes(codes).catch(() => undefined).then(onFini)

  return (
    <main className={styles.page}>
      <h1 className={styles.titre}>Vos codes de récupération</h1>
      <p className={styles.doux}>
        Si vous perdez vos passkeys, un de ces codes rouvrira votre compte <strong>{identifiant}</strong>
        {ouvrentPositions && ' et l\'historique de vos positions'}. Rétro ne pourra plus vous les montrer.
      </p>
      {garderAnciens && <p><strong>Gardez aussi vos codes précédents</strong> : ils ne rouvrent plus le compte, mais ceux qui ouvraient vos positions les ouvrent encore, contrairement aux nouveaux.</p>}
      <Panneau titre="À garder en lieu sûr" precision="Chaque code sert une fois">
        {/* Sans traduction : le navigateur enverrait les codes à un service en ligne */}
        <ol className={styles.codes} translate="no">
          {codes.map((code) => <li key={code}>{presenter(code)}</li>)}
        </ol>
        <p className={styles.doux}>
          Imprimez-les ou rangez-les dans un gestionnaire de mots de passe, mais pas seulement sur cet appareil. Une
          personne qui a un code peut ouvrir votre compte{ouvrentPositions && ' et voir où vous êtes allé'}.
        </p>
        <div className={styles.boutons}>
          <Bouton onClick={() => void imprimer()}>Télécharger le PDF</Bouton>
          <Bouton discret onClick={() => void terminer()}>Mes codes sont en lieu sûr</Bouton>
        </div>
        <p role="alert" className={styles.erreur}>{refuse && 'Le fichier n\'a pas pu être créé. Recopiez les codes, ou réessayez.'}</p>
      </Panneau>
    </main>
  )
}

function feuille(identifiant: string, codes: string[], ouvrentPositions: boolean, garderAnciens: boolean) {
  const date = new Date().toLocaleDateString('fr-FR', { day: 'numeric', month: 'long', year: 'numeric' })
  const pdf = creerPdf(`Codes de récupération de ${identifiant}`, [
    { texte: 'Rétro : codes de récupération', police: 'grasse', taille: 20 },
    { texte: `Compte : ${identifiant}`, ecart: 32 },
    { texte: `Site : ${location.origin}` },
    { texte: `Créés le ${date}. ${garderAnciens ? 'Gardez aussi les précédents, pour vos positions.' : 'Ils remplacent les codes précédents.'}` },
    ...codes.map((code, i) => ({ texte: `${String(i + 1).padStart(2)}.  ${presenter(code)}`, police: 'fixe' as const, taille: 14, ecart: i ? 26 : 40 })),
    { texte: 'Si vous n\'avez plus aucune passkey', police: 'grasse', taille: 13, ecart: 44 },
    { texte: '1. Ouvrez le site et choisissez « J\'ai perdu ma passkey ».', ecart: 24 },
    { texte: '2. Tapez un code de cette page, puis rayez-le : il ne sert qu\'une fois.' },
    { texte: '3. Créez une nouvelle passkey, puis supprimez celles que vous avez perdues.' },
    { texte: 'Gardez cette page en lieu sûr : une personne qui a un code peut ouvrir votre compte.', ecart: 32 },
    { texte: ouvrentPositions
      ? 'Sans passkey ni code, le compte et l\'historique des positions sont perdus.'
      : 'Ces codes rouvrent le compte, mais pas l\'historique des positions.' },
  ])
  return new Blob([pdf], { type: 'application/pdf' })
}
