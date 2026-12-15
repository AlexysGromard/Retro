// Données d'exemple, en attendant l'API : une Clio VI garée à Lyon, un an de kilométrage
// et les trois trajets du jour. Les dates suivent l'heure actuelle pour que l'écran reste vraisemblable.
import type { Commande, Coordonnees, EtatVehicule, PointKilometrage, Trajet, Vehicule } from './types'

export const vehicules: Vehicule[] = [
  { id: 1, modele: 'Clio VI', connecte: true },
  { id: 2, modele: 'Twingo II', connecte: false },
]

const MINUTE = 60_000
const maintenant = new Date()
const ilYa = (minutes: number) => new Date(maintenant.getTime() - minutes * MINUTE)

const DOMICILE: Coordonnees = [4.8467, 45.7485]
const TRAVAIL: Coordonnees = [4.8722, 45.7835]
const COURSES: Coordonnees = [4.8857, 45.7317]

export const trajets: Trajet[] = [
  { id: 't3', debut: ilYa(40 + 26), fin: ilYa(40), depart: COURSES, arrivee: DOMICILE, distanceKm: 4 },
  { id: 't2', debut: ilYa(330 + 17), fin: ilYa(330), depart: TRAVAIL, arrivee: COURSES, distanceKm: 9 },
  { id: 't1', debut: ilYa(600 + 27), fin: ilYa(600), depart: DOMICILE, arrivee: TRAVAIL, distanceKm: 7 },
]

export const etat: EtatVehicule = {
  releveLe: ilYa(4),
  kilometrage: 12_480,
  autonomieKm: 412,
  carburantL: 28,
  position: { coordonnees: DOMICILE, transmiseLe: trajets[0].fin },
}

/** Un an de kilométrage : trajets domicile-travail en semaine, sorties le week-end, deux départs en vacances. */
export const historique: PointKilometrage[] = (() => {
  let graine = 11
  const alea = () => ((graine = (graine * 16807) % 2147483647), graine / 2147483647)
  const n = 367
  const distances: number[] = []
  const jours: Date[] = []
  for (let i = 0; i < n; i++) {
    const jour = new Date(maintenant.getFullYear(), maintenant.getMonth(), maintenant.getDate() - (n - 1 - i))
    const semaine = jour.getDay() % 6 !== 0
    const a = alea(), b = alea()
    let km = semaine ? (a < 0.08 ? 0 : 20 + b * 12) : a < 0.5 ? 0 : 15 + b * 70
    if (jour.getMonth() === 7 && (jour.getDate() === 1 || jour.getDate() === 22)) km = 310
    jours.push(jour)
    distances.push(Math.round(km))
  }
  distances[n - 1] = trajets.reduce((total, t) => total + t.distanceKm, 0)
  const points: PointKilometrage[] = []
  let compteur = etat.kilometrage
  for (let i = n - 1; i >= 0; i--) {
    points.unshift({ jour: jours[i], kilometrage: compteur })
    compteur -= distances[i]
  }
  return points
})()

/** Simule l'envoi d'une commande. L'API dira si la voiture l'a acceptée. */
export function envoyerCommande(_commande: Commande): Promise<boolean> {
  return new Promise((resoudre) => setTimeout(() => resoudre(true), 900))
}
