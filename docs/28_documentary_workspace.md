# 28 — Médiathèque : espace documentaire, spécification cible UI 0.7.0

## Décision

L'Engine est unique et conserve l'autorité des sources, des versions, des
représentations, des octets, des droits et de leur provenance. Les instances
possèdent leur contenu et leurs permissions. Le moteur ne possède pas le sens
interne des Kristals. Les documents 01, 02 et 12 sont préservés comme fondation ;
le présent chapitre précise et fait évoluer leurs prescriptions de présentation.
Le modèle, les contrats, les étapes de validation et les frontières des
propriétaires restent inchangés.

Le produit n'est plus défini seulement par sa table SQLite : il est un espace
de consultation, de classement, de conservation et d'exploration des objets
documentaires. La table reste la représentation de travail principale. Il
n'est ni un CMS ni un moteur sémantique concurrent.

## Parcours et surfaces

Explorer : rechercher, filtrer et consulter.
Organiser : collection, tags et relations.
Acquérir : imports natifs, Skope/EncyK par handoff explicite.
Valider : provenance, droits, preuves d'intégrité et revue humaine.
Diffuser : exports natifs et projections autorisées.
Administrer : paramètres, journaux et diagnostics.

La table, la mosaïque et la vue des relations utilisent la même sélection
(version_uuid), le même inventaire et les mêmes filtres. L'inspecteur de fiche
reste accessible à côté des résultats. Une cible ouverte hors filtre reste
identifiée comme telle. Aucun changement de base ne transporte une sélection
sans revalidation dans le nouveau contexte. Les vues ne créent pas d'objets.

## Relations et versions

Source logique, liaison consommateur, acquisition, représentation, média,
version et identité Kristal sont distincts. Une URL n'est ni un snapshot ni
une preuve de droits. Les relations affichées sont exclusivement déclarées
ou issues d'une jointure physique autorisée (source_representations,
source_snapshots). Les relations non résolues restent consultables.
Les autres versions sont les versions du même media_uuid, sans déduire
une version officiellement courante à partir d'un horodatage.
Les Kristals conservent leur identité sémantique ; le catalogue d'artefacts
peut décrire des références résolues localement sans interpréter leur sens.

## Capacités d'instance

Le manifeste mediatheque.instance.toml décrit le nom, l'identité, le backend,
la visibilité et les racines de contenu. Les fonctionnalités optionnelles
ne sont mises en avant que si leur configuration existe (ex. Textométrie).
Cela ne crée ni nouvelle permission ni garantie de qualification de corpus.
Les routes historiques restent accessibles pour compatibilité.
La présentation s'appuie sur Facet et des contrôles natifs ; une préférence
Streamlit explicite propre à une instance reste préservée.

## Diffusion et limites

Les exports XLSX privés peuvent être liés à la liste exacte de version_uuid
résultant du filtre. Ils restent des opérations natives, auditables, et ne
confèrent aucune publication. Les limites techniques de la lecture doivent
être explicites ; un lot de résultat n'est pas l'inventaire exhaustif si
la limite native est atteinte.

Les futures projections InitkOA, GitHub Audit et Scenario Mosaic doivent
consommer uniquement les références expressément autorisées et respecter les
contrats des destinataires. La revue locale peut indiquer des blocages natifs
et des conditions supplémentaires conservatrices ; ce n'est ni une release
ni une autorisation d'écrire vers un autre système. Aucune publication
automatique, aucune modification de la visibilité pour rendre une projection
possible, aucun accès direct d'un site public à la base privée.
Les trois destinations gardent leurs objets et identités propriétaires.

## Multilingue

Le contrat MULTILINGUE_ARCHITECTURE.md reste normatif pour sa cible.
Langue de l'interface, documents, concepts et réalisation sont indépendants.
Les objets sources et leurs empreintes ne changent jamais pour traduire un
libellé. Les ressources de l'interface doivent progressivement être isolées ;
une traduction ou une qualification multilingue ne peut être supposée.

## État de livraison 0.7.0-ui

Candidat de présentation pour Engine 0.5.1 ; aucune version de contrat
propriétaire n'est promue. Livré : table/mosaïque/relations centrées sur la
fiche active, filtre tags et files de revue, navigation de versions et sources,
aperçu des états de projection, export exact local, accueil adapté à la
présence de la configuration Textométrie. Les 11 pages préexistantes
restent accessibles. Adaptation du modèle visuel UCKK sans dépendance Moodle.

Non livré : injection ou publication dans les destinations distantes,
nouvelle API, nouveau moteur de corpus, qualification multilingue intégrale,
qualification visuelle réelle sur Windows. Les tests de source et les fixtures
ne remplacent pas les tests dans le navigateur de l'opérateur.
