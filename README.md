# ACB93 Rugby Analytics

## Connexion à Supabase

Les scripts `import_xml_to_postgres.py` et `import_xml_to_postgres_2.py`
utilisent la variable d'environnement `SUPABASE_DB_PASSWORD` pour se connecter
à PostgreSQL. Définissez-la dans votre terminal avant d'exécuter un script ;
ne stockez pas le mot de passe dans le dépôt.

Dans PowerShell :

```powershell
$env:SUPABASE_DB_PASSWORD = "votre-mot-de-passe"
```

## Application web

Le front-end se trouve dans `rugby-sankey/`. Les commandes npm (installation,
développement et build) doivent être lancées depuis ce sous-dossier.
