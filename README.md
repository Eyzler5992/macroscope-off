# Copie Open Food Facts pour Macroscope

Chaque nuit à minuit (heure de Paris), le robot GitHub :

1. télécharge l'export complet d'[Open Food Facts](https://world.openfoodfacts.org) (régénéré par eux une fois par jour) ;
2. garde les produits vendus en France qui ont des valeurs nutritionnelles, avec seulement les champs utiles à l'app ;
3. publie le résultat sur GitHub Pages, où l'app Macroscope vient le chercher.

Pour ménager le téléphone, la « base » (tous les produits) n'est reconstruite qu'environ une fois par mois. Les autres nuits, seul un petit « delta » (produits modifiés depuis) est publié.

- Lancer à la main : onglet **Actions** → **Copie Open Food Facts** → **Run workflow** (cocher « Reconstruire la base complète » pour tout refaire).
- Fichiers publiés : `manifest.json` (description), `base-*.tsv.gz` et `delta-*.tsv.gz` (un produit par ligne, colonnes séparées par des tabulations, ordre donné par `fields` dans le manifeste).

Données : Open Food Facts, sous licence [Open Database License (ODbL)](https://opendatacommons.org/licenses/odbl/1-0/).
