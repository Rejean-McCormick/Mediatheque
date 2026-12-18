<!-- koa-documentary-workspace-ui-070:begin -->
> **Évolution documentaire — UI 0.7.0 :** [Espace documentaire cible](../28_documentary_workspace.md). Cette spécification précise et complète les prescriptions de présentation historiques ; les modèles, contrats et frontières propriétaires restent applicables. Le statut de l’Engine reste indépendant de la version UI.
<!-- koa-documentary-workspace-ui-070:end -->

<!-- textometry-doc-v10-qualified:begin -->
> **14 décembre 2026 — Textometry v1.0 qualifiée.** 74 tests unitaires, 138 contrôles fonctionnels, 7 contrôles Edge, 44 empreintes applicatives et 6 fichiers protégés revérifiés. Le faux négatif de chemins Windows a été réévalué sans relancer les audits. Revue visuelle non effectuée; 23 exceptions TEI maintenues. Ne pas confondre v1.0 Textometry avec la version du moteur partagé. Le multilingue textométrique reste à développer. [Documentation actuelle](../TEXTOMETRY_ARCHITECTURE.md).
<!-- textometry-doc-v10-qualified:end -->

<!-- koa-multilingual-v6-20261129:begin -->
> **Référence de développement multilingue :** [Architecture multilingue du dépôt](../MULTILINGUE_ARCHITECTURE.md). Elle décrit le fonctionnement cible achevé et prévaut sur les anciennes orientations linguistiques. Les [adaptations et vérifications du code](../CODE_A_METTRE_A_JOUR_MULTILINGUE.md) sont suivies séparément. Les états de version, preuves historiques, verrous et contrats d’exécution propriétaires restent inchangés.
<!-- koa-multilingual-v6-20261129:end -->

<!-- kOA Doc Server · Docs IA · lot 02 · rédaction dérivée d’une capture, à valider par le propriétaire -->
# Navigation IA — mediatheque

**Rôle observé :** Moteur partagé de garde de sources, versions, représentations et reçus d'intégrité.

**Autorité :** Chaque instance détient son contenu et ses permissions; le moteur n'est ni Kristal ni autorité sémantique.

**Provenance :** `SmartDump_20261120_221507.zip` → `mediatheque_Code_snapshot.zip` (20 novembre 2026). Cette capture ne prouve ni la présence actuelle du dossier Windows, ni un déploiement, ni une qualification.

## Ordre de lecture fondé sur les sources

1. [`README.md`](../../README.md) — source propriétaire présente dans le snapshot.
2. [`docs/03_folder_architecture.md`](../../docs/03_folder_architecture.md) — source propriétaire présente dans le snapshot.
3. [`docs/09_json_validation.md`](../../docs/09_json_validation.md) — source propriétaire présente dans le snapshot.
4. [`docs/10_ps7_contract.md`](../../docs/10_ps7_contract.md) — source propriétaire présente dans le snapshot.
5. [`docs/20_kristal_source_validation_20261002.md`](../../docs/20_kristal_source_validation_20261002.md) — source propriétaire présente dans le snapshot.
6. [`docs/21_deployment_modes.md`](../../docs/21_deployment_modes.md) — source propriétaire présente dans le snapshot.
7. [`docs/UPDATE_0.5.1_VALIDATION_FR.md`](../../docs/UPDATE_0.5.1_VALIDATION_FR.md) — source propriétaire présente dans le snapshot.
8. [`docs/00_START_HERE.instructions.md`](../../docs/00_START_HERE.instructions.md) — source propriétaire présente dans le snapshot.

## Pour une intervention IA

1. Définir le changement envisagé et relire les documents propriétaires ci-dessus.
2. Configurer une instance sœur et son content root, examiner les contrats, puis vérifier intégrité et isolation.
3. Identifier les tests de la révision locale et préserver les traces avant de proposer une modification.
4. Présenter les limites de couverture et demander l’accord du propriétaire avant une opération à effet.

## Limites à ne pas perdre

- Ne jamais copier le moteur dans une instance ni confondre un reçu source avec un droit de publication.
- L’overlay ne certifie pas le produit et n’autorise pas une écriture distante.
- Les contrats et `AGENTS.md` propriétaires priment sur cet index dérivé.
- Le Framework Kristal v11 est une cible documentaire facultative; toute adoption exige un profil explicitement épinglé.

## Aides complémentaires

- [`AI_CONTEXT.md`](AI_CONTEXT.md) — workflow et frontières de confiance propres au dépôt.
- `PROFIL_INGENIERIE.md` — facultatif, mesuré par RepoSurveyor sur le checkout local avec confirmation.
