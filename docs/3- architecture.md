# 3- Architecture
## 3-1-Applications


### **ingest_admin**
- **objectif**: consulter la liste des documents de la base de référence et réaliser les opérations d'administration.
- **Interface**: le dashboard interactif de ```ingest_admin.views.dashboard``` 
    - visualisation de la liste des documents de la base permettant la consultation des documents, de leur scripts et des chunks obtenus après ingestion.
    - lancement des actions ci-dessous:
- **Actions**: définies dans ```ingest_admin.services``` 
    - vers l'app ```sources```:
        - ```ingest_admin.services.add_manual_documents```: ajoute des documents entrés via le formulaire du dashboard
        - ```ingest_admin.services.sync_from_source```: synchronisation avec une base documentaire externe
        - ```ingest_admin.services.script_documents```: scripte le document
    - vers l'app ```ingest```:
        - ```ingest_admin.services.ingest```: lance le pipeline d'ingestion
        - ```ingest_admin.services.purge```: supprime les embeddings mais conserve le document
        - ```ingest_admin.services.delete```: supprime le document et ses embeddings


### **sources**

- **objectif**: gérer l'interface entre la base documentaire ```ingest.models.DocumentRef```donnée à l'ingestion avec les bases documentaires externes. La classe ```ìngest.models.Source```définit la source et la relie au document. Le classe ```source.connectors.*.conectors.CustomedConnector(BaseConnector)```fournit les méthodes spécifiques permettant de récupérer les informations d'une base documentaire distante.
- cas particulier : la classe ```source.connectors.generic.manual.ManualImportConnector(BaseConnector)``` fournit les méthodes permettant de récupérer les informations des documents dans le cas d'un import manuel via le formulaire du dashboard (lien url ou téléchargement).
- **Deux étapes:**

    1. **enregistrement des connecteurs**: au démarrage, recherche automatique de tous les connecteurs correspondant à chaque source :
        - ```sources.apps.py```: éxecution de ```load_all```de ```sources.connectors.__init__.py``` afin d'importer tous les modules de ```sources.connectors```
        - à l'importation de chaque module, les classes décorées par ```@register_connector('source_name')```s'enregistrent automatiquement dans le registre qui est un dictionnaire ```CONNECTORS = {'source_name': CustomedConnector}```. Le décorateur et son registre sont définis dans ```sources.registry.py```. Exemple : on aura dans le registre ```{'manual': ManualImportConnector}```
    2. **exécution**: ```sources.services``` traite les demandes de ```ingest_admin.services```en lien avec les sources :
        - ```sources.services.get_connector``` pour trouver le connecteur associé à la source, en consultant le registre.
        - ```sources.services.add_manual_document``` pour ajouter un document entré via le formulaire du dashboard
        - ```sources.services.update_source``` pour synchroniser les documents avec une base documentaire externe.
        - ```sources.services.script_documents``` pour récupérer les scripts s'ils sont fournis par la base documentaire externe.
        - _les demandes indépendantes de la source (ingestion, purge, suppression d'un document) sont traités dans l'app ```ingest```_
        - Autres fichiers : 
            - ```sources.services.schema``` formats d'échange entre la base docuemntaire externe et les documents de ```ingest.models.DocumentRef```(exemple : ```ources.services.schema.RemoteDocument```)
            - ```sources.services.utils``` : divers utilitaires 
            - ```sources.services.exceptions``` : listes des erreurs pour gérer les problèmes de synchronisation aux bases de données externes.

- Autres fichiers : 


### **ingest**
- pipeline d'ingestion d'un document:
- tables : 
    - ```Collection```: paramètres d'ingestion (modèle d'embedding, chunks, metrics)
    - ```Sources```: 
    - ```DocuementRef```: liste de référence des documents ingérés
    - ```IngestJob```






### **retrieval**




### **chat**



### **user**



### **home**

## 3-2- Modèles


![](img/models.drawio)



### Modèle : DocumentRef







## 3-3- Flux de données
