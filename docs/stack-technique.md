# Stack technique

!!! info "À propos de ce chapitre"
    Ce chapitre décrit les briques structurantes du projet et les raisons de ces choix.
    Les versions exactes des dépendances sont dans `requirements.txt` (source de vérité).
    Les éléments propres à un déploiement client ne figurent pas ici.

## 1. Vue d'ensemble

```mermaid
flowchart TD
    subgraph UI[Interfaces]
        direction LR
        U1[Gestion des documents] ~~~ U2[Retrieval / test] ~~~ U3[Chat avec historique] ~~~ U4[Chat embarqué]
    end

    subgraph APP[Application Django]
        direction LR
        V[Vues et API] ~~~ S[Streaming SSE] ~~~ R[Retriever LangChain] ~~~ C[Configuration runtime]
    end

    subgraph ASYNC[Ingestion asynchrone]
        direction LR
        W[Worker Celery] --> E[Embedding bge-m3]
    end

    subgraph DATA[Données]
        direction LR
        PG[(PostgreSQL + pgvector)] ~~~ RD[(Redis)]
    end

    UI --> APP
    APP --> ASYNC
    APP --> DATA
    ASYNC --> DATA
```

<!-- TODO : décrire en 3-5 lignes le parcours d'une question (de l'interface à la réponse streamée)
     et le parcours d'un document (de l'import à l'indexation). -->

## 2. Technologies utilisées

| Couche | Technologie | Version majeure | Rôle |
|---|---|---|---|
| Framework web | [Django](https://docs.djangoproject.com/) | X.x | Application, ORM, administration, authentification |
| Orchestration RAG | [LangChain](https://python.langchain.com/) | X.x | Chaîne de récupération et de génération |
| Intégration vectorielle | `langchain-postgres` | X.x | Interface LangChain vers pgvector |
| Base de données | [PostgreSQL](https://www.postgresql.org/) | XX | Données applicatives et vecteurs |
| Extension vectorielle | [pgvector](https://github.com/pgvector/pgvector) | X.x | Stockage et recherche de similarité |
| Modèle d'embedding | [BAAI/bge-m3](https://huggingface.co/BAAI/bge-m3) | — | Vectorisation des chunks et des requêtes |
| model_id de génération | *à compléter* | — | Génération des réponses |
| Tâches asynchrones | [Celery](https://docs.celeryq.dev/) | X.x | Ingestion des documents en arrière-plan |
| Broker / cache | [Redis](https://redis.io/) | X.x | File de messages Celery |
| Streaming | Server-Sent Events (SSE) | — | Affichage progressif des réponses du chat |
| Conteneurisation | Docker, docker compose | — | Déploiement et environnement de développement |

## 3. Justification des choix

### 3.1 PostgreSQL + pgvector plutôt qu'une base vectorielle dédiée

- **Contexte** : *à compléter*
- **Choix** : un seul SGBD pour les données applicatives et les vecteurs.
- **Raisons** : *par exemple : un seul service à exploiter, transactions communes, requêtes SQL combinant métadonnées et similarité.*
- **Limites** : *par exemple : volumétrie, performances au-delà d'un certain nombre de vecteurs.*

### 3.2 Séparation des métadonnées applicatives et des données vectorielles

- **Choix** : le modèle Django `Document` porte les métadonnées métier ; la table de vecteurs ne contient que ce qui est nécessaire à la recherche (`cmetadata`).
- **Raisons** : *à compléter.*
- **Conséquence** : *par exemple : le lien entre les deux se fait via un identifiant stocké dans les métadonnées vectorielles.*

### 3.3 `langchain-postgres` et `collection_name`

- **Choix** : *à compléter (pourquoi cette intégration, comment les collections servent à cloisonner).*

### 3.4 BAAI/bge-m3 servi par une image Docker dédiée

- **Raisons du modèle** : *par exemple : qualité multilingue, taille du contexte.*
- **Raisons de l'image dédiée** : *par exemple : isoler les dépendances lourdes, ne charger le modèle qu'une fois.*

### 3.5 Celery + Redis pour l'ingestion

- **Raisons** : *par exemple : l'ingestion est longue (extraction, découpage, vectorisation) et ne doit pas bloquer les requêtes web.*

### 3.6 SSE plutôt que WebSocket pour le chat

- **Raisons** : *par exemple : flux unidirectionnel serveur vers client suffisant, plus simple à déployer derrière un proxy.*

### 3.7 Paramètres de récupération modifiables à chaud

- **Choix** : les paramètres du retriever (nombre de résultats, type de recherche, seuil de score) sont stockés dans un modèle singleton modifiable depuis l'administration.
- **Raisons** : *par exemple : ajuster la qualité sans redéploiement.*

## 4. Infrastructure et services

| Service | Image / origine | Rôle | Dépend de |
|---|---|---|---|
| `web` | image du projet | Application Django | `db`, `redis` |
| `worker` | image du projet | Worker Celery | `db`, `redis` |
| `db` | PostgreSQL avec pgvector | Données et vecteurs | — |
| `redis` | Redis | Broker Celery | — |
| `embeddings` | image custom | Service d'embedding bge-m3 | — |

!!! note "Lancement"
    Les commandes Docker s'exécutent depuis `myproject/` avec le fichier compose indiqué explicitement
    (`docker compose -f <fichier> ...`). Voir le chapitre *Installation*.

<!-- TODO : ajuster les noms de services à ceux du fichier compose réel. -->

## 5. Contraintes et limites connues

- **Ressources** : *RAM / CPU / GPU nécessaires au modèle d'embedding.*
- **Volumétrie** : *ordre de grandeur supporté (documents, chunks).*
- **Compatibilités à surveiller** : *versions liées entre elles (LangChain, `langchain-postgres`, pgvector).*
- **Points de vigilance** : *par exemple : sérialisation des UUID dans les métadonnées JSON, découverte des tâches Celery via `INSTALLED_APPS`.*

## 6. Environnement de développement

| Outil | Usage |
|---|---|
| Python X.x | Version de référence |
| *linter / formateur* | *à compléter* |
| *framework de test* | *à compléter* |
| MkDocs + Material | Génération de cette documentation (`mkdocs serve`) |

## 7. Réutilisation sur un autre déploiement

| Générique (réutilisable tel quel) | À adapter par déploiement |
|---|---|
| Pipeline d'ingestion et de récupération | Connecteurs vers les bases documentaires |
| Configuration runtime du retriever | Droits d'accès et authentification |
| Infrastructure docker compose | Variables d'environnement et secrets |

<!-- TODO : compléter selon l'architecture réelle des apps Django. -->
