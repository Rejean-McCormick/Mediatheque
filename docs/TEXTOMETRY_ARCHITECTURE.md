# Médiathèque — Extension Textometry

**Révision documentaire : 2026-12-12 · extension v0.8.1.**

Cette fiche décrit l'extension locale réellement livrée de v0.1 à v0.8.1. Elle complète les contrats du moteur partagé, notamment `03_folder_architecture.md`, `04_sqlite_data_model.md`, `10_ps7_contract.md`, `12_gui_spec.md` et `25_source_authority.md`, sans les remplacer. La version de base du moteur reste celle qualifiée par ses propres contrats (0.5.1 dans le snapshot disponible) : **Textometry 0.8.1 n'est pas une nouvelle version globale du moteur.** Les preuves de validation de l'instance sont dans `mediatheque-catho/docs/TEXTOMETRY_ETAT_20261212.md`.

## 1. Frontières

- Un seul Kristal de référence, `urn:kristal:state:charte-universelle`, candidat v0.1.0 : 4 dimensions, 16 domaines, 128 thèmes. Les 27 notions spécialisées sont distinctes des thèmes. Aucune nouvelle identité Kristal n'est créée par une occurrence ou une communauté statistique.
- Le moteur `mediatheque` contient les services et l'interface partagés. L'instance sœur `mediatheque-catho` porte ses données, sa configuration et ses politiques. `textometry.instance.toml` active explicitement l'extension et désigne le stockage de corpus. Le manifeste principal et les contrats historiques ne sont pas changés.
- `01_DB/koa_mediatheque.sqlite` reste le catalogue natif. `01_DB/thematic-local-la.sqlite` est l'index thématique latin et ses statistiques. L'index anglais reste indépendant. Aucun transfert automatique de notices vers le catalogue natif, aucun changement de schéma du catalogue natif.
- Les textes et XML demeurent dans le stockage Corpus_Catholicum. Le moteur consulte les données en lecture seule (SQLite `mode=ro`, `query_only`); l'acquisition et le raffinement TEI sont des outils explicites distincts. Serveur local uniquement, confirmation de recherche non commerciale. Aucune publication, redistribution de corpus ou synchronisation distante implicite.

## 2. Architecture des composants livrés

Chemins relatifs au moteur partagé :

| Composant | Responsabilité |
|---|---|
| `06_GUI/koa_mediatheque_gui/pages/09_Textometrie.py` | Entrée Streamlit, routage et recherche simple/croisée, documents, historique |
| `06_GUI/koa_mediatheque_gui/koa_mediatheque/services/textometry_service.py` | Configuration, validation de version, accès SQL, calibration, profils, texte vérifié |
| `…/textometry_mesh.py` | Intersections, positions et profils locaux, références persistantes |
| `…/textometry_map.py` et `textometry_map_ui.py` | Cartes du corpus, des documents et passages |
| `…/textometry_relations.py` et `textometry_relations_ui.py` | Communautés, chemins, documents et passages apparentés |
| `…/textometry_bibliography.py` et `textometry_bibliography_ui.py` | Catalogue candidat, groupes, familles, révision documentée, chronologie |
| `…/textometry_tei.py`, `textometry_tei_ui.py`, `textometry_tei_alignment.py` | Provenance TEI, catalogue source, alignement, navigation structurelle |
| `05_TOOLS/Run-TEI.py` et `Refine-TEI.py` | Acquisition/état et raffinement ciblé local |
| `tests/python/test_textometry_*.py` | Tests unitaires |
| `tests/python/verify_textometry_instance.py` et `verify_textometry_*_ui.py` | Contrôles sur instance réelle et AppTest |

Le module de consultation a été ajouté à partir de v0.3. La compilation v0.1/v0.2 est effectuée dans `KatholiK/Corpus_Catholicum`, pas dans la page Streamlit.

## 3. Contrat positionnel et textométrique

`metadata`, `documents`, `rules`, `postings` : provenance, version, documents, règles lexicales et postings compressés par règle/document. Les positions sont des offsets Unicode du texte UTF-8 décodé sans conversion de fins de ligne, BOM retiré, base zéro et fin exclusive. Les couples delta-début / longueur sont des uint32 little-endian compressés zlib. Le fichier source est contrôlé par SHA-256 avant consultation. Les inflexions générées par GF et les règles lexicales sont des candidats, pas des lemmatisations contextuelles certaines.

`stat_meta`, `stat_state`, `stat_docs`, `stat_targets`, `stat_profiles`, `stat_errors`, `stat_global`, `stat_distribution`, `stat_forms`, `stat_pairs` : extension additive v0.2. Une cible compte une fois chaque début de mot distinct; les différents spans et règles restent accessibles. Ne pas additionner les totaux inter-cibles. Les formes originales ne constituent pas le vocabulaire intégral. La normalisation de recherche (NFKC, casse, ligatures, accents, j/i et v/u) ne modifie jamais l'objet original.

Mesures : effectif; densité par 1000 mots; couverture = proportion des blocs fixes de 200 mots positifs; DP = demi-somme des écarts absolus entre proportions d'occurrences et de longueur des blocs; pics glissants 50/200/1000 mots; sections synthétiques de 1000 mots positives. Les cooccurrences de thèmes sont des blocs de 200 mots avec départs distincts (une seule position commune ne suffit pas). Une intersection croisée de cibles dans un bloc peut, elle, être satisfaite par une même position : ne pas assimiler ces deux mesures.

### Calibration et modes de recherche

Les percentiles des presets sont calculés par rang le plus proche parmi les documents positifs d'au moins 200 mots. Au moins 20 documents admissibles par cible pour appliquer les presets. Les filtres supplémentaires sont conjonctifs.

| Mode | Contrat |
|---|---|
| Exhaustive | Tout profil positif, y compris document court ou cible rare |
| Essentielle | (>=2 occurrences et densité >= P90 conditionnel) OU pic200 >= max(2,P90 conditionnel du pic) |
| Concentrée | Seuil du pic200 de la recherche essentielle |
| Transversale | >=2 occurrences, >=2 sections synthétiques positives, couverture >= P75 conditionnel |
| Spécifique | Rapport de densité document/corpus, non p-valeur |

Pas de seuil percentile fabriqué pour une cible rare; consultation exhaustive toujours possible. Le classement n'est pas une validation doctrinale.

## 4. Navigation et relations

Recherche croisée de 2 à 8 cibles dans un document ou un bloc fixe de 200 mots, profil multithématique, forme originale -> lemme candidat -> thème -> autres documents. Historique limité à 100 passages de session. Les références JSON identifient la source, l'empreinte, la version et les bornes; elles ne contiennent pas le passage original.

Cartographie : 128 thèmes, graphe recentrable, 4 à 24 voisins, filtres de domaine/effectif/lift, profils comparés jusqu'à 4 documents. Les positions géométriques du graphe ne représentent pas des distances sémantiques. Les libellés de signaux lexicaux anglais ne sont pas des intitulés officiels traduits du Kristal.

Relations v0.6 : poids `ln(lift) * n/(n+s)` avec paramètres par défaut `n >= 100`, `lift >= 1,1`, `s = 100`. Fusion gloutonne déterministe à gain positif de modularité pondérée (résolution 1), pas d'optimum global garanti. Dijkstra, coût inverse du poids; les chemins ne sont pas des inférences logiques. Similarité documentaire : cosinus sur racine carrée des effectifs des 128 thèmes, IDF optionnel `1+ln((D+1)/(df+1))`; zéros pour absences; pas de matrice de toutes les paires matérialisée. Passages apparentés : présélection de 1 à 100 documents (40 par défaut), puis classement de leurs blocs fixes; résultat non exhaustif à l'échelle de tout le corpus. NumPy est une dépendance existante de Streamlit.

## 5. Bibliographie et TEI

Les groupes v0.7 sont issus des noms de fichiers (titre, attribution), non des identités historiques résolues. Une révision locale facultative `03_IMPORTS/textometry-bibliography-reviewed.csv` lie référence et SHA-256; justification obligatoire; date de composition uniquement documentée. Les profils de groupes utilisent la somme des mots, les absences de thèmes sont incluses. La comparaison de deux textes (maximum 500 000 mots chacun) utilise les ensembles de suites de cinq mots (NFC et casse, accents et j/v conservés), Jaccard et inclusions directionnelles. Aucune fusion automatique ni détection exhaustive des quasi-doublons.

La v0.8 ajoute les assertions de source TEI (titre, auteur, responsabilité, dates, identifiants, bibliographie, langues, droits) avec chemin et attributs XML. Elles restent séparées des révisions humaines. Une mention de date n'est pas automatiquement une date de composition; un identifiant n'est pas une résolution d'autorité. Les reçus et catalogue TEI restent locaux, hors SQLite et hors Git.

Le schéma de reçus reste `tei-0.8.0` après le correctif logiciel v0.8.1. L'alignement vérifie les empreintes XML et TXT et les limites des tokens. `exact_whitespace` : égalité après normalisation des seuls espaces; `exact_substring` : corps unique contenu dans le texte; `exact_insertion` : insertion unique vérifiée, pas de rattachement à travers l'insertion; `exact_xml_prefix` : caractère initial XML non lexical en trop. Les divergences plus complexes restent non alignées. Les jalons sont des ancres, pas des divisions à compter; le raffinement ne mappe pas les ancres vides. Bornes token à base zéro, fin exclusive, fin caractère au prochain mot ou fin de texte, et non nécessairement à la ponctuation XML exacte. Le bouton de navigation ouvre au plus les 200 premiers mots d'une division alignée. Ce n'est pas encore un profil statistique de toute la division.

## 6. Prochain chantier : v0.9 (non livré)

Réutiliser les postings et les plages éditoriales attestées. Pas de nouvelle charte, pas de nouvelle base externe, pas de reconstruction des 26 millions d'associations.

Critères de conception à valider avant implémentation :

1. Arborescence selon les vrais chemins et attributs XML; distinguer divisions, titres, paragraphes, vers et jalons. Les divisions non alignées doivent rester visibles sans statistiques positionnelles fabriquées.
2. Compter les débuts de mots distincts par cible et division sur intervalles `[début, fin)`; décider explicitement et tester le traitement d'une expression traversant une limite. Conserver toutes les références de règles. Dénominateur = longueur réelle de la division, non sa longueur supposée.
3. Une occurrence peut appartenir à un livre et à son chapitre. Ne jamais sommer aveuglément les niveaux imbriqués ni des plages qui se recouvrent; calculer les agrégats sur l'union des positions distinctes. Une ancre vide n'a pas de densité.
4. Spécificité interne : distinguer la densité de la division et du reste du document, en traitant les dénominateurs nuls. Progression et comparaison par divisions homologues; conserver les fenêtres statistiques uniformes en parallèle.
5. Recherche croisée et comparaison de divisions authentiques avec navigation à la source. Commencer par calcul à la demande et mesurer avant d'envisager un cache additionnel versionné; éviter la matérialisation de toutes les combinaisons 4,45 M × 910.
6. Tests synthétiques : imbrication, limites, chevauchements, ancres, divisions vides, divergences, déduplication, intégrité. Puis mesurer sur l'instance réelle, rejouer les contrôles existants, vérifier le navigateur. La pertinence sémantique et la résolution bibliographique restent des chantiers séparés.

Ces critères sont une feuille de route, non la description d'une fonction déjà disponible.
