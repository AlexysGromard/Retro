import type { Coordonnees, Releve, Trajet } from './types'

// Seuils à confirmer avec de vrais trajets (hypothèses H-1 et H-2 du cahier des charges).

/** En dessous, un changement de position vient de l'imprécision du GPS */
const DEPLACEMENT_M = 100
/** Au-delà, le compteur a forcément augmenté : s'il n'a pas changé, c'est qu'il est en retard */
const MANOEUVRE_M = 1000
/** Immobile au moins ce temps : le trajet est terminé, et le compteur a eu le temps d'arriver */
const ARRET_MS = 10 * 60_000
/**
 * Entre deux positions datées, temps qui reste une fois la route faite à VITESSE_ROUTE_KMH : au-delà, la voiture s'est
 * arrêtée à la première. La Clio VI n'envoie sa position qu'en arrivant (H-1), mais d'autres pourraient le faire en route.
 */
const ARRET_COURT_MS = 3 * 60_000
const VITESSE_ROUTE_KMH = 80
/** Plusieurs relevés manqués : on ne sait plus ce que la voiture a fait entre-temps */
const COUPURE_MS = 30 * 60_000
/** Vitesse moyenne supposée entre deux changements, pour reconnaître une pause */
const VITESSE_KMH = 50
/**
 * Vitesses supposées pour déduire la durée de la distance : les premiers kilomètres sont souvent en ville, et les longs
 * trajets sur autoroute. Chaque ligne : jusqu'à combien de kilomètres, et à quelle vitesse.
 */
const ALLURES: [number, number][] = [[10, 30], [50, 65], [Infinity, 100]]
/** Une moyenne supérieure montre que l'heure de départ est fausse */
const VITESSE_MAX_KMH = 130

/** Dernier endroit où la voiture était garée. */
interface Arret {
  kilometrage: number
  position: Coordonnees
  /** Date GPS la plus récente ; null si la voiture ne date pas ses positions */
  positionLe: number | null
  /** Dernier relevé qui a apporté une nouvelle date GPS sans que la voiture ait bougé */
  redateeLe: number | null
  arriveeLe: number
  /** Heure d'arrivée à afficher ; null si on ne l'a pas vue arriver ou si l'heure est trop incertaine */
  gareeLe: number | null
  vuLe: number
}

/** Ce qui a changé depuis le dernier arrêt. Le compteur et la position peuvent arriver l'un après l'autre. */
interface Mouvement {
  kilometrage: number
  position: Coordonnees
  positionLe: number | null
  /** Premier et dernier relevés qui ont montré un changement */
  debutLe: number
  changeLe: number
  /** Dernier relevé où le compteur a augmenté, puis où la position a changé ; null si ce n'est pas arrivé */
  compteurLe: number | null
  lieuLe: number | null
  /** Date GPS d'arrivée à la position actuelle, si elle est utilisable */
  arriveeGps: number | null
  /** Un seul des deux a changé, et l'autre a bien été relu depuis : ce n'est pas un simple retard */
  confirme: boolean
  coupure: boolean
  vuLe: number
}

export interface Parcours {
  /** Du plus ancien au plus récent */
  trajets: Trajet[]
  /** null si la voiture roule peut-être, ou si son heure d'arrivée n'est pas connue */
  gareeDepuis: Date | null
}

/**
 * Trajets reconstitués à partir de relevés triés par date (EF-10, EF-11).
 * Le résultat ne dépend que des relevés : les mêmes donnent toujours les mêmes trajets.
 */
export function reconstituer(releves: Releve[]): Parcours {
  const trajets: Trajet[] = []
  let arret: Arret | undefined
  let mouvement: Mouvement | undefined
  // Tant que l'un des deux est inconnu, il n'y a pas de point de départ
  let compteurInitial: number | null = null
  let lieuInitial: Pick<Arret, 'position' | 'positionLe'> | undefined
  let dernierReleve = 0
  /** Premier relevé où le compteur est passé sous la valeur connue */
  let reculLe: number | null = null

  /** Nouvel arrêt à la fin d'un mouvement : trajet, ou manœuvre trop courte pour le compteur. */
  function terminer(depart: Arret, m: Mouvement): Arret {
    if (estTrajet(m)) trajets.push(creerTrajet(depart, m, false))
    return {
      kilometrage: m.kilometrage, position: m.position, positionLe: m.positionLe, redateeLe: null,
      arriveeLe: arriveeDe(m), gareeLe: m.coupure && m.arriveeGps === null ? null : arriveeDe(m), vuLe: m.vuLe,
    }
  }

  for (const r of releves) {
    const debut = r.depuis.getTime(), fin = r.jusqua.getTime()
    const ecart = debut - dernierReleve
    dernierReleve = fin
    const connu = mouvement ?? arret

    // Une date dans le futur est inutilisable. Plus ancienne que la dernière connue, c'est une ancienne réponse de Renault.
    const gpsLu = r.position?.transmiseLe?.getTime() ?? null
    const dateLue = gpsLu !== null && gpsLu <= fin + COUPURE_MS ? gpsLu : null
    const perimee = dateLue !== null && dateLue < (connu?.positionLe ?? -Infinity)
    const lieu = perimee ? undefined : r.position?.coordonnees
    const lieuDate = perimee ? null : dateLue

    // Un compteur à zéro est une valeur manquante. Il ne recule pas non plus : on ignore une valeur plus basse,
    // sauf si elle dure, car c'est alors l'ancienne qui était fausse.
    const compteurLu = r.kilometrage || null
    const recule = compteurLu !== null && connu !== undefined && compteurLu < connu.kilometrage
    if (recule) reculLe ??= debut
    else if (compteurLu !== null) reculLe = null
    const repart = recule && reculLe !== null && fin - reculLe >= COUPURE_MS
    const compteur = recule && !repart ? null : compteurLu
    if (repart) {
      if (arret && mouvement && complet(mouvement)) trajets.push(creerTrajet(arret, mouvement, false))
      compteurInitial = reculLe = null
      lieuInitial = connu
      arret = mouvement = undefined
    }

    if (!arret) {
      compteurInitial = compteur ?? compteurInitial
      if (lieu) lieuInitial = { position: lieu, positionLe: lieuDate }
      if (compteurInitial !== null && lieuInitial) {
        const { position, positionLe } = lieuInitial
        arret = {
          kilometrage: compteurInitial, position, positionLe, redateeLe: null,
          arriveeLe: Math.min(positionLe ?? debut, debut), gareeLe: null, vuLe: fin,
        }
      }
      continue
    }

    const avant: Arret | Mouvement = mouvement ?? arret
    const roule = compteur !== null && compteur > avant.kilometrage
    const deplace = lieu !== undefined && metres(lieu, avant.position) > DEPLACEMENT_M
    const dateChangee = lieuDate !== null && lieuDate > (avant.positionLe ?? -Infinity)

    if (roule || deplace) {
      if (mouvement) {
        // Arrêt court : une nouvelle arrivée est signalée ailleurs. Le compteur doit avoir changé en même temps que
        // la position, sinon on ne sait pas à quel trajet vont ses kilomètres.
        const { compteurLe, lieuLe, arriveeGps } = mouvement
        const arretCourt = compteurLe !== null && lieuLe !== null && compteurLe <= lieuLe && arriveeGps !== null
          && roule && deplace && dateChangee
          && lieuDate - arriveeGps - dureeMs(compteur - avant.kilometrage, VITESSE_ROUTE_KMH) >= ARRET_COURT_MS
        // Trop de temps entre les deux changements : la voiture s'est forcément arrêtée
        const arrivee = dateChangee ? Math.min(lieuDate, debut) : debut
        const route = dureeMs(roule ? compteur - avant.kilometrage : 0, VITESSE_KMH)
        const pause = arrivee - route - (complet(mouvement) ? arriveeDe(mouvement) : mouvement.changeLe)
        if (arretCourt || (pause >= COUPURE_MS && (complet(mouvement) || mouvement.confirme))) {
          arret = terminer(arret, mouvement)
          mouvement = undefined
        }
      }
      const m: Mouvement = mouvement ?? {
        kilometrage: arret.kilometrage, position: arret.position, positionLe: arret.positionLe,
        debutLe: debut, changeLe: debut, compteurLe: null, lieuLe: null, arriveeGps: null,
        confirme: false, coupure: false, vuLe: fin,
      }
      mouvement = m
      const dejaComplet = complet(m)
      if (roule) {
        m.kilometrage = compteur
        m.compteurLe = debut
      }
      if (deplace) {
        m.position = lieu
        m.lieuLe = debut
      }
      // Date absente, ou antérieure au départ : inutilisable
      const gps = lieuDate !== null && lieuDate > arret.arriveeLe ? Math.min(lieuDate, debut) : null
      if (deplace || (gps !== null && dateChangee)) m.arriveeGps = gps
      m.changeLe = debut
      m.confirme = false
      // La seconde donnée arrive longtemps après la première : il a pu se passer autre chose entre-temps,
      // sauf si seul le compteur était en retard, car la voiture n'a pas quitté son lieu d'arrivée
      const tardif = !dejaComplet && complet(m) && deplace && debut - m.debutLe > COUPURE_MS
      if (ecart > COUPURE_MS || tardif) m.coupure = true
    }

    if (!mouvement) {
      arret.vuLe = fin
      if (dateChangee) {
        arret.redateeLe = debut
        arret.positionLe = lieuDate
      }
      continue
    }

    mouvement.vuLe = fin
    if (dateChangee) mouvement.positionLe = lieuDate
    if (mouvement.compteurLe === null) {
      if (compteur !== null && metres(arret.position, mouvement.position) <= MANOEUVRE_M) mouvement.confirme = true
    } else if (mouvement.lieuLe === null && lieu) {
      // Avec son ancienne date, la position ne prouve pas que la voiture est revenue : Renault a pu la garder en mémoire.
      // La nouvelle date a aussi pu arriver juste avant le compteur.
      const dejaRedatee = arret.redateeLe !== null && mouvement.debutLe - arret.redateeLe <= COUPURE_MS
      if (dejaRedatee) mouvement.arriveeGps ??= arret.positionLe
      if (dejaRedatee || arret.positionLe === null || mouvement.positionLe !== arret.positionLe) mouvement.confirme = true
    }
    const immobile = complet(mouvement)
      ? fin - arriveeDe(mouvement) >= ARRET_MS
      : mouvement.confirme && fin - mouvement.changeLe >= COUPURE_MS
    if (immobile) {
      arret = terminer(arret, mouvement)
      mouvement = undefined
    }
  }

  if (arret && mouvement && estTrajet(mouvement)) trajets.push(creerTrajet(arret, mouvement, true))
  return { trajets, gareeDepuis: !mouvement && arret?.gareeLe ? new Date(arret.gareeLe) : null }
}

const complet = (m: Mouvement) => m.compteurLe !== null && m.lieuLe !== null

/** Les deux ont changé ou, pour un aller-retour, le compteur seul alors que la position a bien été relue. */
const estTrajet = (m: Mouvement) => complet(m) || (m.compteurLe !== null && m.confirme)

export const dureeMs = (km: number, kmh: number) => (km / kmh) * 3_600_000

/** Durée la plus probable d'un trajet dont on ne connaît que la distance */
export function dureeProbableMs(km: number): number {
  let duree = 0, faits = 0
  for (const [jusqua, kmh] of ALLURES) {
    duree += dureeMs(Math.max(0, Math.min(km, jusqua) - faits), kmh)
    faits = jusqua
  }
  return duree
}

/** Date GPS de l'arrivée ou, à défaut, premier relevé qui l'a montrée. */
const arriveeDe = (m: Mouvement) => m.arriveeGps ?? Math.min(m.compteurLe ?? Infinity, m.lieuLe ?? Infinity)

function creerTrajet(depart: Arret, m: Mouvement, provisoire: boolean): Trajet {
  const km = m.kilometrage - depart.kilometrage
  const fin = arriveeDe(m)
  const debutProbable = fin - dureeProbableMs(km)
  // La voiture était déjà partie quand Renault donnait encore son ancienne position
  const tropRapide = depart.vuLe > fin - dureeMs(km, VITESSE_MAX_KMH)
  let debut = depart.vuLe
  if (tropRapide) debut = Math.max(debutProbable, depart.arriveeLe)
  else if (m.coupure) {
    debut = Math.max(debutProbable, depart.vuLe)
    // Elle était déjà partie au premier changement, sauf s'il est trop ancien pour venir de ce trajet
    if (debut - m.debutLe < COUPURE_MS) debut = Math.min(debut, m.debutLe)
  }
  return {
    // Ne change pas quand un trajet provisoire s'allonge
    id: new Date(depart.vuLe).toISOString(),
    debut: new Date(debut),
    fin: new Date(fin),
    depart: depart.position,
    arrivee: m.position,
    distanceKm: Math.round(km * 10) / 10,
    allerRetour: metres(depart.position, m.position) <= DEPLACEMENT_M,
    departApproximatif: tropRapide || m.coupure,
    coupure: m.coupure,
    provisoire,
  }
}

/** Distance à vol d'oiseau (formule de haversine). */
export function metres([lon1, lat1]: Coordonnees, [lon2, lat2]: Coordonnees): number {
  const rad = Math.PI / 180
  const a = Math.sin(((lat2 - lat1) * rad) / 2) ** 2
    + Math.cos(lat1 * rad) * Math.cos(lat2 * rad) * Math.sin(((lon2 - lon1) * rad) / 2) ** 2
  return 2 * 6_371_000 * Math.asin(Math.sqrt(a))
}
