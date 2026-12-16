# Médiathèque — Extension Textometry

**Révision documentaire : 2026-12-14 · extension Textometry v1.0, qualifiée automatiquement sur Windows.**

Cette fiche décrit l'extension locale réellement livrée de v0.1 à v0.9.2.1. Elle complète les contrats du moteur partagé, notamment `03_folder_architecture.md`, `04_sqlite_data_model.md`, `10_ps7_contract.md`, `12_gui_spec.md` et `25_source_authority.md`, sans les remplacer. La version de base du moteur reste celle qualifiée par ses propres contrats (0.5.1 dans le snapshot disponible) : **Textometry 1.0 n'est pas une nouvelle version globale du moteur.** Les preuves de validation de l'instance sont dans `mediatheque-catho/docs/TEXTOMETRY_ETAT_20261212.md`.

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
| `…/textometry_structure.py`, `textometry_structure_ui.py` | Profils structurels, fréquences et densités internes |
| `…/textometry_structure_search.py`, `textometry_structure_search_ui.py` | Hiérarchie par chemin TEI, intersections exactes, navigation et carte locale |
| `…/textometry_structure_compare.py`, `textometry_structure_compare_ui.py` | Comparaison, références éditoriales, divisions apparentées |
| `05_TOOLS/Audit-Structure*.py`, `Audit-TextometryRelease.py` | Audits locaux en lecture seule |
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

## 6. Textométrie structurelle (v0.9–v0.9.2.1)

- `structure-0.9.0` : calcul à la demande sur 128 thèmes. Les positions des notions sont exclues. Le début d'une expression dans `[first,end)` suffit, même si sa fin dépasse la division; dédupliquer les débuts par thème. Dénominateurs en mots, densité/1000, ratio au reste du document (indéfini si dénominateur nul), fréquence attendue `L*N/W`, pic glissant de 200 mots. Aucun test de significativité implicite. Les thèmes absents restent inclus. Les jalons ne sont pas comptés; couverture sur union des intervalles, jamais somme des niveaux imbriqués.
- `structure-search-0.9.1` : hiérarchie des chemins XML, ancêtres les plus proches présents, divisions non alignées sans statistiques. Intersection ET de 2 à 8 thèmes, présélection exhaustive par `stat_profiles`, puis comptage exact par division. La même position peut satisfaire plusieurs thèmes; la carte locale distingue positions partagées et distinctes. Filtres de type, longueur, minimum, classement par minimum des effectifs/densités/ratios. Compte total et meilleurs 1 000 en interface; pas de matrice matérialisée. Passage vers plus petite division englobante, sinon recouvrements partiels signalés.
- `structure-compare-0.9.2` : 2 à 4 divisions, 128 dimensions, fréquences, densités, écart max-min, thèmes communs et propres. Cosinus sur racine carrée des effectifs, IDF documentaire facultatif identique à v0.6; profil nul sans cosinus. Recherche apparentée bornée à 1–100 documents présélectionnés (40 par défaut), analyse exacte des divisions filtrées de ces documents, pas exhaustive du corpus. Les résultats de similarité sont descriptifs et non doctrinaux.
- `koa.editorial-reference/1` : identité document, référence source, version index, révision XML, SHA-256 TXT/XML, chemin, type, `first/end`, `start_char/end_char`; début inclus, fin exclusive. `koa.editorial-selection/1` contient 1–4 références; validation complète avant import/réouverture. Les exports comparaison et similarité ne sont pas des sélections importables. Aucun texte original exporté.
- v0.9.2.1 : le changement de route interne ne réécrit pas `mesh_view` après instanciation; `queue_structure` prépare `str_mode` et `str_pending` avant les widgets internes. Navigation externe par callback. Ne pas réintroduire l'écriture tardive d'un widget Streamlit.

## 7. Contrat de consolidation v1.0

Le paquet v1.0 rassemble les fichiers applicatifs et tests des 12 livraisons v0.3 à v0.9.2.1, sans changement des services métier ni migration de schéma. Il ajoute un audit de référence et un scénario navigateur facultatif. Les versions de schéma restent inchangées. Le manifeste de livraison enregistre les empreintes des fichiers et les versions antérieures acceptées; l'installateur refuse les conflits locaux, préserve une configuration d'instance existante et sauvegarde les fichiers remplacés. L'installation est une opération de code, pas une reconstruction des données.

`Validate-Textometry-v10.py` rejoue les 74 tests unitaires, 3 574 effectifs, audits intégraux structure/recherche, audit comparaison et 8 familles AppTest (138 contrôles attendus), vérifie l'identité des données et compare SHA-256 des bases/configuration/calibration avant/après. Il mesure trois grandes œuvres sans seuil de performance arbitraire. Playwright peut tester la navigation, les téléchargements et la réimportation effective via un serveur isolé en boucle locale; son absence ou un échec n'est pas un succès. Les logs restent locaux; seul le diagnostic JSON est compressé. L'examen visuel humain demeure distinct.

La qualification v1.0 a été exécutée sur une seule installation Windows consolidée, puis clôturée le 14 décembre 2026. Les 74 tests unitaires, les 138 contrôles fonctionnels cumulés, les 7 contrôles Edge, les 13 contrôles d’intégrité et les 3 574 vérifications statistiques sont positifs. Les 44 empreintes applicatives (hors configuration locale) et les 6 fichiers protégés ont été revérifiés. Le faux négatif final du validateur Windows (séparateurs de chemins) a été réévalué par QualificationFix, sans rejouer les tests; le rapport original reste conservé. `complete`, `automated_complete` et `browser_qualified` sont vrais; `visual_review_done` reste faux. Les 23 exceptions TEI restent explicitement admises, sans affaiblissement du parseur. L'extension anglaise/multilingue est un chantier ultérieur, sans nouveau Kristal ni mélange de positions entre langues.

## 8. Gel et évolution

Le gel concerne le socle latin qualifié, pas la totalité du moteur partagé ni les futurs corpus. Toute modification des règles lexicales, de la normalisation, des offsets ou des sources exige une nouvelle identité de compilation et une qualification appropriée. L’extension multilingue doit auditer les dépendances linguistiques, préserver les données latines et garder les calibrations propres aux corpus. Les comparaisons interlinguistiques ne sont pas livrées en v1.0.
