const nombres = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 0 })

export const nombre = (n: number) => nombres.format(n)

export const heure = (d: Date) => d.toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' })

/** « il y a 4 min », « il y a 2 h », « il y a 3 j » (ENF-21) */
export function ilYa(d: Date, maintenant: Date): string {
  const minutes = Math.max(Math.floor((maintenant.getTime() - d.getTime()) / 60_000), 0)
  if (minutes < 1) return "à l'instant"
  if (minutes < 60) return `il y a ${minutes} min`
  const heures = Math.floor(minutes / 60)
  if (heures < 24) return `il y a ${heures} h`
  return `il y a ${Math.floor(heures / 24)} j`
}

/** « Aujourd'hui », « Hier » ou « lun. 7 déc. » */
export function jourRelatif(d: Date, maintenant: Date): string {
  const minuit = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime()
  const ecart = Math.round((minuit(maintenant) - minuit(d)) / 86_400_000)
  if (ecart === 0) return "Aujourd'hui"
  if (ecart === 1) return 'Hier'
  return d.toLocaleDateString('fr-FR', { weekday: 'short', day: 'numeric', month: 'short' })
}

/** « 20:25 », « hier à 20:25 » ou « lun. 7 déc. à 20:25 » */
export function momentRelatif(d: Date, maintenant: Date): string {
  const jour = jourRelatif(d, maintenant)
  return jour === "Aujourd'hui" ? heure(d) : `${jour.toLowerCase()} à ${heure(d)}`
}

export function duree(debut: Date, fin: Date): string {
  const minutes = Math.round((fin.getTime() - debut.getTime()) / 60_000)
  return minutes < 60 ? `${minutes} min` : `${Math.floor(minutes / 60)} h ${String(minutes % 60).padStart(2, '0')}`
}
