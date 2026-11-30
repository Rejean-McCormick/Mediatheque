<!-- koa-multilingual-v6-20261129:begin -->
> **Référence de développement multilingue :** [Architecture multilingue du dépôt](docs/MULTILINGUE_ARCHITECTURE.md). Elle décrit le fonctionnement cible achevé et prévaut sur les anciennes orientations linguistiques. Les [adaptations et vérifications du code](docs/CODE_A_METTRE_A_JOUR_MULTILINGUE.md) sont suivies séparément. Les états de version, preuves historiques, verrous et contrats d’exécution propriétaires restent inchangés.
<!-- koa-multilingual-v6-20261129:end -->

# Consignes agents — mediatheque

Ce fichier est une **proposition de navigation** issue du snapshot du 20 novembre 2026; si le propriétaire dispose de consignes plus récentes, elles priment.

- Commencer par [`docs/ai/INDEX.md`](docs/ai/INDEX.md) et [`docs/ai/AI_CONTEXT.md`](docs/ai/AI_CONTEXT.md).
- Domaine : Moteur partagé de garde de sources, versions, représentations et reçus d'intégrité.
- Frontière : Chaque instance détient son contenu et ses permissions; le moteur n'est ni Kristal ni autorité sémantique.
- Prudence : Ne jamais copier le moteur dans une instance ni confondre un reçu source avec un droit de publication.
- Ne pas agir sur Git, données privées, déploiements, permissions ou preuves de maturité sans validation explicite.
- Exécuter seulement les tests du propriétaire après vérification de leurs préconditions; conserver les résultats et refus.
- Ne pas imposer Kristal Framework v11 pour lire ou documenter un dépôt historique.
