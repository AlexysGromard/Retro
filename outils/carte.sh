#!/bin/sh
# Télécharge le fond de carte de Rétro dans site/public/carte :
# un extrait PMTiles des données OpenStreetMap (build Protomaps), ses polices et ses icônes.
# Le site sert ensuite ces fichiers lui-même : le navigateur ne contacte aucun tiers (ENF-36).
#
#   outils/carte.sh exemple   # Lyon, pour développer avec les données d'exemple (quelques dizaines de Mo)
#   outils/carte.sh 3.6,44.1,7.2,46.5   # autre zone : ouest,sud,est,nord en degrés
#   outils/carte.sh france    # France métropolitaine, pour le serveur (plusieurs Go)
#
# Protomaps voit la zone demandée : prendre une région entière plutôt que les alentours de son domicile.
#
# Nécessite l'outil pmtiles (https://docs.protomaps.com/pmtiles/cli), par exemple : brew install pmtiles
set -eu

case "${1:-exemple}" in
  exemple) ZONE="4.70,45.65,5.00,45.85" ;;
  france) ZONE="-5.3,41.3,9.7,51.2" ;;
  *)
    ZONE="$1"
    NOMBRE='-?[0-9]+(\.[0-9]+)?'
    printf '%s\n' "$ZONE" | grep -Eqx -e "$NOMBRE,$NOMBRE,$NOMBRE,$NOMBRE" &&
      echo "$ZONE" | awk -F, '{ exit !($1 >= -180 && $1 < $3 && $3 <= 180 && $2 >= -85 && $2 < $4 && $4 <= 85) }' || {
        echo "Zone inconnue : $1 (exemple, france ou ouest,sud,est,nord)" >&2
        exit 1
      }
    ;;
esac
ZOOM="${RETRO_CARTE_ZOOM:-15}"
# Version épinglée des polices et icônes (github.com/protomaps/basemaps-assets)
ASSETS="028c18f713baecad011301ff7a69acc39bcc2ae7"

command -v pmtiles >/dev/null || { echo "pmtiles est introuvable : installez-le (brew install pmtiles)." >&2; exit 1; }

DOSSIER="$(cd "$(dirname "$0")/.." && pwd)/site/public/carte"
TEMP="$(mktemp -d)"
trap 'rm -rf "$TEMP"' EXIT
mkdir -p "$DOSSIER"

BUILD="$(curl -fsS https://build-metadata.protomaps.dev/builds.json | python3 -c 'import json, sys; print(json.load(sys.stdin)[-1]["key"])')"
echo "Extrait de https://build.protomaps.com/$BUILD (zone $ZONE, zoom max $ZOOM)…"
pmtiles extract "https://build.protomaps.com/$BUILD" "$TEMP/fond.pmtiles" --bbox="$ZONE" --maxzoom="$ZOOM"
mv "$TEMP/fond.pmtiles" "$DOSSIER/fond.pmtiles"

echo "Polices et icônes…"
curl -fsSL "https://github.com/protomaps/basemaps-assets/archive/$ASSETS.tar.gz" | tar -xzf - -C "$TEMP"
SOURCE="$TEMP/basemaps-assets-$ASSETS"
rm -rf "$DOSSIER/polices" "$DOSSIER/sprites"
mkdir -p "$DOSSIER/polices" "$DOSSIER/sprites/v4"
for POLICE in "Noto Sans Regular" "Noto Sans Medium" "Noto Sans Italic"; do
  cp -R "$SOURCE/fonts/$POLICE" "$DOSSIER/polices/"
done
cp "$SOURCE/fonts/OFL.txt" "$DOSSIER/polices/"
cp "$SOURCE"/sprites/v4/dark* "$DOSSIER/sprites/v4/"

du -sh "$DOSSIER"
echo "Fond de carte prêt."
