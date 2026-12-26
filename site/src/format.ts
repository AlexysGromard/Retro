const nombres = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 0 })

export const nombre = (n: number) => nombres.format(n)

const distances = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 1 })

/** Certaines voitures donnent leur kilométrage avec des décimales, d'où des trajets de quelques mètres */
export const distance = (km: number) => (km < 0.1 ? 'moins de 100 m' : `${distances.format(km)} km`)

/** « 0 » ou « 12,3 » : au contraire de `distance`, ne pas avoir roulé est une réponse */
export const kilometres = (km: number) => distances.format(km)

const euros = new Intl.NumberFormat('fr-FR', { style: 'currency', currency: 'EUR' })
export const prix = (n: number) => euros.format(n)

const auLitre = new Intl.NumberFormat('fr-FR', { style: 'currency', currency: 'EUR', minimumFractionDigits: 3, maximumFractionDigits: 3 })
/** Les stations affichent des millièmes d'euro */
export const prixAuLitre = (n: number) => `${auLitre.format(n)}/L`

export const heure = (d: Date) => d.toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' })

/** « vers 08:05 », arrondi à 5 minutes en dessous pour ne pas dépasser l'heure d'arrivée */
export const heureApproximative = (d: Date) => `vers ${heure(new Date(Math.floor(d.getTime() / 300_000) * 300_000))}`

/** « il y a 4 min », « il y a 2 h », « il y a 3 j » (ENF-21) */
export function ilYa(d: Date, maintenant: Date): string {
  const minutes = Math.max(Math.floor((maintenant.getTime() - d.getTime()) / 60_000), 0)
  if (minutes < 1) return "à l'instant"
  if (minutes < 60) return `il y a ${minutes} min`
  const heures = Math.floor(minutes / 60)
  if (heures < 24) return `il y a ${heures} h`
  return `il y a ${Math.floor(heures / 24)} j`
}

export const date = (d: Date, options: Intl.DateTimeFormatOptions) => d.toLocaleDateString('fr-FR', options)

/** « 26 décembre 2026 », d'après une date de l'API */
export const enDate = (iso: string) => date(new Date(iso), { day: 'numeric', month: 'long', year: 'numeric' })

/** « 26 décembre 2026 à 14:03 » */
export const enDateEtHeure = (iso: string) => `${enDate(iso)} à ${heure(new Date(iso))}`

/** L'année n'est écrite que si ce n'est pas l'année en cours */
const anneeSi = (d: Date, maintenant: Date) => (d.getFullYear() === maintenant.getFullYear() ? {} : { year: 'numeric' } as const)

/** « jeudi 24 décembre », « du 21 au 27 décembre » ou « décembre 2026 » */
export function nomPeriode(pas: 'jour' | 'semaine' | 'mois', debut: Date, fin: Date, maintenant: Date): string {
  if (pas === 'mois') return date(debut, { month: 'long', year: 'numeric' })
  const long = { day: 'numeric', month: 'long', ...anneeSi(fin, maintenant) } as const
  if (pas === 'jour') return date(debut, { weekday: 'long', ...long })
  return `du ${debut.getMonth() === fin.getMonth() ? debut.getDate() : date(debut, { day: 'numeric', month: 'long' })} au ${date(fin, long)}`
}

/** « Aujourd'hui », « Hier » ou « lun. 7 déc. » */
export function jourRelatif(d: Date, maintenant: Date): string {
  const minuit = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime()
  const ecart = Math.round((minuit(maintenant) - minuit(d)) / 86_400_000)
  if (ecart === 0) return "Aujourd'hui"
  if (ecart === 1) return 'Hier'
  return d.toLocaleDateString('fr-FR', { weekday: 'short', day: 'numeric', month: 'short', ...anneeSi(d, maintenant) })
}

/** « 20:25 », « hier à 20:25 » ou « lun. 7 déc. à 20:25 » */
export function momentRelatif(d: Date, maintenant: Date): string {
  const jour = jourRelatif(d, maintenant)
  return jour === "Aujourd'hui" ? heure(d) : `${jour.toLowerCase()} à ${heure(d)}`
}

const enMinutes = (debut: Date, fin: Date) => Math.round((fin.getTime() - debut.getTime()) / 60_000)

export const duree = (debut: Date, fin: Date) => dureeDe(enMinutes(debut, fin))

/** Durée estimée, sans faire croire à une précision à la minute */
export function dureeApproximative(debut: Date, fin: Date): string {
  const minutes = enMinutes(debut, fin)
  return `environ ${dureeDe(minutes < 10 ? Math.max(minutes, 1) : Math.round(minutes / 5) * 5)}`
}

function dureeDe(minutes: number): string {
  return minutes < 60 ? `${minutes} min` : `${Math.floor(minutes / 60)} h ${String(minutes % 60).padStart(2, '0')}`
}
