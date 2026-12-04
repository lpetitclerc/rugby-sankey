from ast import pattern
from multiprocessing.dummy import connection
import os
from pydoc import text
import re
import shutil
import subprocess
import sys
import psycopg2
import xmltodict
import uuid
from psycopg2 import sql

#test presence des 2 arguments saison et journee
if len(sys.argv) != 3:
    print("Usage: python import_xml_to_postgres.py <saison> <journee>")
    sys.exit(1)     

#recupérer les arguments de la ligne de commande
saison = sys.argv[1]
journee = sys.argv[2]

# 1. Chemin vers le dossier contenant les fichiers XML
dossier_xml = os.path.join("..", "data", saison, journee)

# 2. Vérifier que le dossier existe
if not os.path.exists(dossier_xml):
    raise FileNotFoundError(f"Le dossier {dossier_xml} est introuvable.")

# 3. Génération d'un uuid_match à partir du nom de fichier pour chaque match, certains match sont scindés en 2 fichiers, 1 par mi_temps
def generer_uuid_match_depuis_nom_fichier(nom_fichier):
    # Utilisation d'un UUID de namespace standard (par exemple, DNS)
    namespace = uuid.NAMESPACE_DNS
    # structure du nom de fichier : YYYYMMDD-Jxx-EQUIPE_1-Posistion sur la video au debut du match( G pour gauche ou D pour droite)-equipe_2-posistion sur la video-MT1 ou MT2 suivant la mi temps (facultatif).xml
    # Génération de l'UUID basé sur le nom de fichier sans la mi-temps
    # Supprimer la partie concernant la mi-temps (MT1 ou MT2) du nom de fichier
    nom_fichier_sans_mi_temps = re.sub(r"-(MT1|MT2)\.xml$", ".xml", nom_fichier)
    fichier_uuid = uuid.uuid5(namespace, nom_fichier_sans_mi_temps)
    return fichier_uuid

# 4. Génération d'un UUID pour chaque séquence (melee, touche, etc.) en combinant l'UUID du match et l'ID de la séquence
def generer_uuid_sequence(uuid_match, id_sequence):
    # Convertir l'UUID du match en chaîne
    uuid_match_str = str(uuid_match)
    # Créer une chaîne unique combinant l'UUID du match et l'ID de la séquence
    chaine_unique = f"{uuid_match_str}:{id_sequence}"
    # Utiliser un espace de noms fixe (par exemple, NAMESPACE_DNS)
    namespace = uuid.NAMESPACE_DNS
    # Générer l'UUID déterministe
    uuid_sequence = uuid.uuid5(namespace, chaine_unique)
    return uuid_sequence

# Découpe la vidéo portant le même nom que le fichier XML en un extrait par
# possession. Les timestamps XML sont supposés être exprimés en secondes.
def decouper_video_par_possession(
    chemin_fichier_xml,
    uuid_match,
    mitemps,
    possession_instances,
    diviseur_timestamp=1,
):
    if shutil.which("ffmpeg") is None:
        raise RuntimeError("FFmpeg est introuvable. Installez-le et vérifiez qu'il est dans le PATH.")

    chemin_video = os.path.splitext(chemin_fichier_xml)[0] + ".mp4"
    if not os.path.isfile(chemin_video):
        print(f"⚠️ Vidéo introuvable, découpage ignoré : {chemin_video}")
        return

    # Un sous-dossier par vidéo évite tout conflit entre plusieurs matchs.
    dossier_sortie = os.path.join(
        os.path.dirname(chemin_video),
        "possessions",
        os.path.splitext(os.path.basename(chemin_video))[0],
    )
    os.makedirs(dossier_sortie, exist_ok=True)

    nb_extraits = 0
    for possession in possession_instances:
        debut = float(possession.get("start")) / diviseur_timestamp
        fin = float(possession.get("end")) / diviseur_timestamp
        duree = fin - debut

        if debut < 0 or duree <= 0:
            print(
                f"⚠️ Possession {possession.get('ID')} ignorée : "
                f"timestamps invalides ({debut} -> {fin})."
            )
            continue

        id_possession = (
            f"{mitemps}_{possession.get('ID')}"
            if mitemps
            else possession.get("ID")
        )
        uuid_possession = generer_uuid_sequence(uuid_match, id_possession)
        chemin_sortie = os.path.join(dossier_sortie, f"{uuid_possession}.mp4")

        # Réencodage pour obtenir une coupe précise, même si le timestamp ne
        # correspond pas exactement à une image clé de la vidéo source.
        commande = [
            "ffmpeg",
            "-hide_banner",
            "-loglevel", "error",
            "-y",
            "-ss", str(debut),
            "-i", chemin_video,
            "-t", str(duree),
            "-map", "0:v?",
            "-map", "0:a?",
            "-c:v", "libx264",
            "-preset", "fast",
            "-crf", "20",
            "-c:a", "aac",
            "-movflags", "+faststart",
            chemin_sortie,
        ]
        subprocess.run(commande, check=True)
        nb_extraits += 1

    print(f"🎬 {nb_extraits} extrait(s) créé(s) dans {dossier_sortie}")

# 3. Connexion à PostgreSQL
def get_db_connection():
    return psycopg2.connect(
        host="aws-1-eu-west-1.pooler.supabase.com",
        port=5432,
        database="postgres",
        user="postgres.ahhbctjqjbrtauunttmo",
        password=os.environ["SUPABASE_DB_PASSWORD"],
        sslmode="require",
        connect_timeout=10,
    )


try:
    conn = get_db_connection()
    print("Connexion à Supabase réussie !")
    conn.close()
except psycopg2.Error as e:
    print("Erreur PostgreSQL :", e)

# Fonction pour extraire les données d'une instance
def extract_data(instance):
    data = {
        "ID": instance.get("ID"),
        "code": instance.get("code"),
        "start": int(instance.get("start", 0) or 0),
        #"start": instance.get("start"),
        "end": instance.get("end"),
        "equipe": None,
        "phase": None,
        "resultat": None,
        "sortie": None,
        "Coordinate start x": None,
        "Coordinate start y": None,
        "Coordinate end x": None,
        "Coordinate end y": None,
        "Coordinate unique x": None,
        "Coordinate unique y": None,
        "zone": None,
        "duree_ruck": None,
        "contest_ruck": None,
        "situation_avant_ruck":None,
        "type_perte_balle":None,
        "joueuse":None,
        "type_jeu_main":None
    }

    # Parcourir les labels pour extraire les valeurs
    labels = instance.get("label", [])
    if isinstance(labels, dict):
        labels = [labels]

    for label in labels:
        group = label.get("group")
        text = label.get("text")
        if group == "resultat":
            data["resultat"] = text
        elif "zone" in group :
            data["zone"] = text
        elif group == "sortie":
            data["sortie"] = text
        elif group == "-3s":
            data["duree_ruck"] = text
        elif group == "contest":
            data["contest_ruck"] = text
        elif group == "situation":
            data["situation_avant_ruck"] = text
        elif group == "Coordinate start x":
            data["Coordinate start x"] = text
        elif group == "Coordinate end x":
            data["Coordinate end x"] = text
        elif group == "Coordinate start y":
            data["Coordinate start y"] = text
        elif group == "Coordinate end y":
            data["Coordinate end y"] = text
        elif group == "Coordinate unique x":
            data["Coordinate unique x"] = text
        elif group == "Coordinate unique y":
            data["Coordinate unique y"] = text
        elif group == "type_perte_balle":
            data["type_perte_balle"] = text
        elif group == "origine_faute":
            data["origine_faute"] = text
        elif group == "joueuse":
            data["joueuse"] = text
        elif group == "type_jeu_main":
            data["type_jeu_main"] = text

    code = instance.get("code", "")
    if "-" in code:
        equipe, phase = code.split("-", 1)  # Split seulement sur le premier "_"
        data["equipe"] = equipe.strip()
        data["phase"] = phase.strip()

    else:
        data["phase"] = code.strip()
    
    return data

# 4. Fonction pour insérer les données d'un fichier XML
def inserer_donnees_depuis_xml(chemin_fichier, conn, uuid_match):
    try:
        with open(chemin_fichier, "r", encoding="utf-8") as xml_file:
            data = xmltodict.parse(xml_file.read())
        # Expression régulière pour extraire les informations
        pattern = r"(\d{8})-J(\d+)-([^-]+)-([^-]+)-([^-]+)-([^-]+)(?:-([^\.]+))?\.xml"
        match = re.match(pattern, chemin_fichier.split("\\")[-1])

        if match:
            date = match.group(1)
            journee = f"J{match.group(2)}"
            equipe1 = match.group(3)
            placement_equipe1 = match.group(4)
            equipe2 = match.group(5)
            placement_equipe2 = match.group(6)
            mitemps = match.group(7)  # MT2 dans ton exemple
        else:
            raise ValueError("Le nom du fichier ne correspond pas au format attendu.")

        cursor = conn.cursor()

        # 1.1 suppression du match si precedement importé
        cursor.execute(
            sql.SQL("""
                DELETE FROM public.match
                WHERE uuid_match = %s
            """),
            (str(uuid_match),)
        )
        # 1.2 Insérer les informations du match, uuid, date,journée, equipe et emplacement choisis pour le codeage des positions x,y
        cursor.execute(
            sql.SQL("""
                INSERT INTO public.match (
                    uuid_match, saison, date, journee, equipe_domicile,placement_equipe_domicile,equipe_exterieur,placement_equipe_exterieur
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                ;
            """),
            (
                str(uuid_match),
                saison,
                date,
                journee,
                equipe1,
                placement_equipe1,
                equipe2,
                placement_equipe2
            )
        )

        # 2. Accéder aux instances
        instances = data.get("file", {}).get("ALL_INSTANCES", {}).get("instance", [])
        if isinstance(instances, dict):
            instances = [instances]

        # 2.1 Filtrer les instances où le code contient "Secuencia"
        sequence_instances = []
        for instance in instances:
            code = instance.get("code", "")
            if code and ("Secuencia" in code or "Séquence" in code):
                sequence_instances.append(extract_data(instance))

        # 2.2 Filtrer les instances où le code contient "Mêlée"
        melee_instances = []
        for instance in instances:
            code = instance.get("code", "")
            if code and "Mêlée" in code:
                melee_instances.append(extract_data(instance))
        
        # 2.3 Filtrer les instances où le code contient "Touche"
        touche_instances = []
        for instance in instances:
            code = instance.get("code", "")
            if code and "Touche" in code:
                touche_instances.append(extract_data(instance))
        
        # 2.4 Filtrer les instances où le code contient "coup envoi"
        coup_envoi_instances = []
        for instance in instances:
            code = instance.get("code", "")
            if code and "d'envoi" in code:
                coup_envoi_instances.append(extract_data(instance))
        
        # 2.5 Filtrer les instances où le code contient "ballon perdu"
        ballon_perdu_instances = []
        for instance in instances:
            code = instance.get("code", "")
            if code and "perdu" in code:
                ballon_perdu_instances.append(extract_data(instance))
        
        # 2.6 Filtrer les instances où le code contient "jeu au pied"
        jeu_pied_instances = []
        for instance in instances:
            code = instance.get("code", "")
            if code and "Jeu au pied" in code:
                jeu_pied_instances.append(extract_data(instance))
        
        # 2.7 Filtrer les instances où le code contient "penalite"
        penalite_instances = []
        for instance in instances:
            code = instance.get("code", "")
            if code and "Pénalité" in code:
                penalite_instances.append(extract_data(instance))
        
        # 2.8 Filtrer les instances où le code contient "Try" ou "Essai"
        essai_instances = []
        for instance in instances:
            code = instance.get("code", "")
            if code and ("Try" in code or "Essai" in code):
                essai_instances.append(extract_data(instance))

        # 2.9 Filtrer les possession où le code contient "Possession"
        possession_instances = []
        for instance in instances:
            code = instance.get("code", "")
            if code and "Possession" in code:
                possession_instances.append(extract_data(instance))
        #afficher le nombre de possession trouvées        
        #print(f"Nombre de possessions trouvées : {len(possession_instances)}")
        
        # Trier par start croissant
        possession_instances.sort(key=lambda x: x.get("start", 0))

        # Calculer l'ordre
        for ordre, possession in enumerate(possession_instances, start=1):
            possession["ordre_possession"] = ordre

        # 2.10 Filtrer les instances où le code contient "ruck"
        ruck_instances = []
        for instance in instances:
            code = instance.get("code", "")
            if code and "Ruck" in code:
                ruck_instances.append(extract_data(instance))
        
        # 2.11 Filtrer les instances où le code contient "renvoi"
        renvoi_embut_instances = []
        for instance in instances:
            code = instance.get("code", "")
            if code and "Renvoi ligne de but" in code:
                renvoi_embut_instances.append(extract_data(instance))

        # 2.12 Filtrer les instances où le code contient "22 metros"
        renvoi_22_instances = []
        for instance in instances:
            code = instance.get("code", "")
            if code and "22 metros" in code:
                renvoi_22_instances.append(extract_data(instance))

        # 2.13 Filtrer les instances où le code contient "Jeu à la main"
        jeu_mains_instances = []
        for instance in instances:
            code = instance.get("code", "")
            if code and "Jeu à la main" in code:
                jeu_mains_instances.append(extract_data(instance))

        # 3.1 Insérer chaque instance dans la base (table instance)
        for instance in instances:
        # Si mitemps n'est pas vide, on concatène mitemps et l'ID de l'instance
            if mitemps:
                combined_id = f"{mitemps}_{instance.get('ID')}"
                uuid_instance = generer_uuid_sequence(uuid_match, combined_id)
            else:
                uuid_instance = generer_uuid_sequence(uuid_match, instance.get("ID"))
            
            cursor.execute(
                sql.SQL("""
                    INSERT INTO public.instance (
                        uuid_instance, code, debut, fin,uuid_match
                    )
                    VALUES (%s, %s, %s, %s,%s)
                    ;
                """),
                (
                    str(uuid_instance),
                    instance.get("code"),
                    instance.get("start"),
                    instance.get("end"),
                    str(uuid_match)
                )
            )
        
        # 4 Insérer chaque sequence dans la base (table sequence)
        for sequence in sequence_instances:
            # Si mitemps n'est pas vide, on concatène mitemps et l'ID de l'instance
            if mitemps:
                combined_id = f"{mitemps}_{sequence.get('ID')}"
                uuid_sequence = generer_uuid_sequence(uuid_match, combined_id)
            else:
                uuid_sequence = generer_uuid_sequence(uuid_match, sequence.get("ID"))
                    
            cursor.execute(
                sql.SQL("""
                    INSERT INTO public.sequence (
                        uuid_sequence, uuid_match, equipe_debut_sequence, phase_debut_sequence, timestamp_debut_sequence, x_debut_sequence, y_debut_sequence, equipe_fin_sequence, phase_fin_sequence, timestamp_fin_sequence, x_fin_sequence, y_fin_sequence
                    )
                    VALUES (%s, %s, null, null, %s, null, null,null,null,%s,null,null)
                    ;
                """),
                (
                    str(uuid_sequence),
                    str(uuid_match),
                    sequence.get("start"),
                    sequence.get("end")
                )
            )

        # 5.1 Insérer chaque melee dans la base (table melee)
        for melee in melee_instances:
            # Si mitemps n'est pas vide, on concatène mitemps et l'ID de l'instance
            if mitemps:
                combined_id = f"{mitemps}_{melee.get('ID')}"
                uuid_melee = generer_uuid_sequence(uuid_match, combined_id)
            else:
                uuid_melee = generer_uuid_sequence(uuid_match, melee.get("ID"))

            cursor.execute(
                sql.SQL("""
                    INSERT INTO public.melee (
                        uuid_melee, equipe, resultat_melee,sortie_melee, timestamp_debut_melee, timestamp_fin_melee, x_melee, y_melee,zone_melee ,uuid_match
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s,%s,%s,%s)
                    ;
                """),
                (
                    str(uuid_melee),
                    melee.get("equipe"),
                    melee.get("resultat"),
                    melee.get("sortie"),
                    melee.get("start"),
                    melee.get("end"),
                    melee.get("Coordinate unique x"),
                    melee.get("Coordinate unique y"),
                    melee.get("zone"),
                    str(uuid_match)
                )
            )

        # 5.2 correction des coordonnées des melees
        cursor.execute(
            sql.SQL("""
                with placement_melee as 
                (select melee.*
                        ,CASE WHEN melee.equipe = match.equipe_domicile then placement_equipe_domicile else placement_equipe_exterieur end placement_equipe
                from public.melee
                inner join public.match on (melee.uuid_match = match.uuid_match)
                where match.uuid_match = %s)

                UPDATE public.melee set 
                --x_melee = case placement_equipe when 'G' then placement_melee.x_melee else 100 - placement_melee.x_melee end
                x_melee = case placement_equipe when 'G' then placement_melee.x_melee else placement_melee.x_melee end
                ,y_melee = case placement_equipe when 'G' then 70 - placement_melee.y_melee else placement_melee.y_melee end
                FROM placement_melee 
                WHERE melee.uuid_melee = placement_melee.uuid_melee
                AND melee.uuid_match = %s
            """),
            (
                str(uuid_match),
                str(uuid_match)
            )
        )
        
        # 6.1 Insérer chaque touche dans la base (table touche)
        for touche in touche_instances:
            # Si mitemps n'est pas vide, on concatène mitemps et l'ID de l'instance
            if mitemps:
                combined_id = f"{mitemps}_{touche.get('ID')}"
                uuid_touche = generer_uuid_sequence(uuid_match, combined_id)
            else:
                uuid_touche = generer_uuid_sequence(uuid_match, touche.get("ID"))
            cursor.execute(
                sql.SQL("""
                    INSERT INTO public.touche (
                        uuid_touche, equipe, resultat_touche,sortie_touche, timestamp_debut_touche, timestamp_fin_touche, x_touche, y_touche,zone_touche,uuid_match
                    )
                    VALUES (%s, %s, %s, %s,%s, %s, %s, %s,%s,%s)
                    ;
                """),
                (
                    str(uuid_touche),
                    touche.get("equipe"),
                    touche.get("resultat"),
                    touche.get("sortie"),
                    touche.get("start"),
                    touche.get("end"),
                    touche.get("Coordinate unique x"),
                    touche.get("Coordinate unique y"),
                    touche.get("zone"),
                    str(uuid_match)
                )
            )
        # 6.2 correction des coordonnées des touches
        cursor.execute(
            sql.SQL("""
                with placement_touche as 
                    (select touche.*,
                            CASE
                            WHEN y_touche >= 65 AND y_touche <= 75 THEN 70  -- Si proche de 70
                            WHEN y_touche >= -5 AND y_touche <= 5 THEN 0    -- Si proche de 0
                            ELSE y_touche  -- Conserve la valeur si elle n'est pas proche de 0 ou 70
                            END AS y_touche_arrondi
                            ,CASE WHEN touche.equipe = match.equipe_domicile then placement_equipe_domicile else placement_equipe_exterieur end placement_equipe
                    from public.touche
                    inner join public.match on (touche.uuid_match = match.uuid_match)
                    where match.uuid_match = %s)

                    UPDATE public.touche set 
                    --x_touche = case placement_equipe when 'G' then placement_touche.x_touche else 100 - placement_touche.x_touche end
                    x_touche = case placement_equipe when 'G' then placement_touche.x_touche else placement_touche.x_touche end
                    ,y_touche = case placement_equipe when 'G' then 70 - y_touche_arrondi else y_touche_arrondi end
                    FROM placement_touche 
                    WHERE touche.uuid_touche = placement_touche.uuid_touche
                    AND touche.uuid_match = %s
            """),
            (
                str(uuid_match),
                str(uuid_match)
            )
        )

        # 7.1 Insérer chaque coup envoi dans la base (table coup_envoi)
        for coup_envoi in coup_envoi_instances: 
            # Si mitemps n'est pas vide, on concatène mitemps et l'ID de l'instance
            if mitemps:
                combined_id = f"{mitemps}_{coup_envoi.get('ID')}"
                uuid_coup_envoi = generer_uuid_sequence(uuid_match, combined_id)
            else:
                uuid_coup_envoi = generer_uuid_sequence(uuid_match, coup_envoi.get("ID"))
            cursor.execute(
                sql.SQL("""
                    INSERT INTO public.coup_envoi (
                        uuid_coup_envoi, equipe, resultat_coup_envoi,timestamp_debut_coup_envoi,x_coup_envoi, y_coup_envoi,zone_coup_envoi,uuid_match
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s,%s)
                    ;
                """),
                (
                    str(uuid_coup_envoi),
                    coup_envoi.get("equipe"),
                    coup_envoi.get("type_perte_balle"),
                    coup_envoi.get("start"),
                    coup_envoi.get("Coordinate unique x"),
                    coup_envoi.get("Coordinate unique y"),
                    coup_envoi.get("zone"),
                    str(uuid_match)
                )
            )

        # 7.2 correction des coordonnées des coup_envoi
        cursor.execute(
            sql.SQL("""
                with placement_coup_envoi as 
                (select coup_envoi.*
                        ,CASE WHEN coup_envoi.equipe = match.equipe_domicile then placement_equipe_domicile else placement_equipe_exterieur end placement_equipe
                from public.coup_envoi
                inner join public.match on (coup_envoi.uuid_match = match.uuid_match)
                where match.uuid_match = %s)

                UPDATE public.coup_envoi set 
                --x_coup_envoi = case placement_equipe when 'G' then placement_coup_envoi.x_coup_envoi else 100 - placement_coup_envoi.x_coup_envoi end
                x_coup_envoi = case placement_equipe when 'G' then placement_coup_envoi.x_coup_envoi else placement_coup_envoi.x_coup_envoi end
                ,y_coup_envoi = case placement_equipe when 'G' then 70 - placement_coup_envoi.y_coup_envoi else placement_coup_envoi.y_coup_envoi end
                FROM placement_coup_envoi 
                WHERE coup_envoi.uuid_coup_envoi = placement_coup_envoi.uuid_coup_envoi
                AND coup_envoi.uuid_match = %s
            """),
            (
                str(uuid_match),
                str(uuid_match)
            )
        )
    
        # 8.1 Insérer chaque ballon perdu dans la base (table ballon_perdu)
        for ballon_perdu in ballon_perdu_instances:
            # Si mitemps n'est pas vide, on concatène mitemps et l'ID de l'instance
            if mitemps:
                combined_id = f"{mitemps}_{ballon_perdu.get('ID')}"
                uuid_ballon_perdu = generer_uuid_sequence(uuid_match, combined_id)
            else:
                uuid_ballon_perdu = generer_uuid_sequence(uuid_match, ballon_perdu.get("ID"))
            cursor.execute(
                sql.SQL("""
                    INSERT INTO public.ballon_perdu (
                        uuid_ballon_perdu, equipe, resultat_ballon_perdu,timestamp_debut_ballon_perdu,timestamp_fin_ballon_perdu,x_ballon_perdu, y_ballon_perdu,zone_ballon_perdu,uuid_match
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s,%s)
                    ;
                """),
                (
                    str(uuid_ballon_perdu),
                    ballon_perdu.get("equipe"),
                    ballon_perdu.get("type_perte_balle"),
                    ballon_perdu.get("start"),
                    ballon_perdu.get("end"),
                    ballon_perdu.get("Coordinate unique x"),
                    ballon_perdu.get("Coordinate unique y"),
                    ballon_perdu.get("zone"),
                    str(uuid_match)
                )
            )
        
        # 8.2 correction des coordonnées des ballon_perdu  
        cursor.execute(
        sql.SQL("""
            with placement_ballon_perdu as 
            (select ballon_perdu.*
                    ,CASE WHEN ballon_perdu.equipe = match.equipe_domicile then placement_equipe_domicile else placement_equipe_exterieur end placement_equipe
            from public.ballon_perdu
            inner join public.match on (ballon_perdu.uuid_match = match.uuid_match)
            where match.uuid_match = %s)

            UPDATE public.ballon_perdu set 
            --x_ballon_perdu = case placement_equipe when 'G' then placement_ballon_perdu.x_ballon_perdu else 100 - placement_ballon_perdu.x_ballon_perdu end
            x_ballon_perdu = case placement_equipe when 'G' then placement_ballon_perdu.x_ballon_perdu else placement_ballon_perdu.x_ballon_perdu end
            ,y_ballon_perdu = case placement_equipe when 'G' then 70 - placement_ballon_perdu.y_ballon_perdu else placement_ballon_perdu.y_ballon_perdu end
            FROM placement_ballon_perdu 
            WHERE ballon_perdu.uuid_ballon_perdu = placement_ballon_perdu.uuid_ballon_perdu
            AND ballon_perdu.uuid_match = %s
        """),
            (
                str(uuid_match),
                str(uuid_match)
            )
        )
        
        # 9.1 Insérer chaque jeu au pied dans la base (table jeu_au_pied)   
        for jeu_pied in jeu_pied_instances:
            # Si mitemps n'est pas vide, on concatène mitemps et l'ID de l'instance
            if mitemps:
                combined_id = f"{mitemps}_{jeu_pied.get('ID')}"
                uuid_jeu_pied = generer_uuid_sequence(uuid_match, combined_id)
            else:
                uuid_jeu_pied = generer_uuid_sequence(uuid_match, jeu_pied.get("ID"))

            cursor.execute(
                sql.SQL("""
                    INSERT INTO public.jeu_pied (
                        uuid_jeu_pied, equipe, resultat_jeu_pied,timestamp_debut_jeu_pied,timestamp_fin_jeu_pied,x_debut_jeu_pied, y_debut_jeu_pied,x_fin_jeu_pied, y_fin_jeu_pied,zone_jeu_pied,uuid_match
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s,%s)
                    ;
                """),
                (
                    str(uuid_jeu_pied),
                    jeu_pied.get("equipe"),
                    jeu_pied.get("resultat"),
                    jeu_pied.get("start"),
                    jeu_pied.get("end"),
                    jeu_pied.get("Coordinate start x"),
                    jeu_pied.get("Coordinate start y"),
                    jeu_pied.get("Coordinate end x"),
                    jeu_pied.get("Coordinate end y"),
                    jeu_pied.get("zone"),
                    str(uuid_match)
                )

            )

        # 9.2 correction des coordonnées des jeu_pied  
        cursor.execute(
        sql.SQL("""
            with placement_jeu_pied as 
            (select jeu_pied.*
                    ,CASE WHEN jeu_pied.equipe = match.equipe_domicile then placement_equipe_domicile else placement_equipe_exterieur end placement_equipe
            from public.jeu_pied
            inner join public.match on (jeu_pied.uuid_match = match.uuid_match)
            where match.uuid_match = %s)

            UPDATE public.jeu_pied set 
            --x_debut_jeu_pied = case placement_equipe when 'G' then placement_jeu_pied.x_debut_jeu_pied else 100 - placement_jeu_pied.x_debut_jeu_pied end
            x_debut_jeu_pied = case placement_equipe when 'G' then placement_jeu_pied.x_debut_jeu_pied else placement_jeu_pied.x_debut_jeu_pied end
            ,y_debut_jeu_pied = case placement_equipe when 'G' then 70 - placement_jeu_pied.y_debut_jeu_pied else placement_jeu_pied.y_debut_jeu_pied end
            --,x_fin_jeu_pied = case placement_equipe when 'G' then placement_jeu_pied.x_fin_jeu_pied else 100 - placement_jeu_pied.x_fin_jeu_pied end
            ,x_fin_jeu_pied = case placement_equipe when 'G' then placement_jeu_pied.x_fin_jeu_pied else placement_jeu_pied.x_fin_jeu_pied end
            ,y_fin_jeu_pied = case placement_equipe when 'G' then 70 - placement_jeu_pied.y_fin_jeu_pied else placement_jeu_pied.y_fin_jeu_pied end
            FROM placement_jeu_pied 
            WHERE jeu_pied.uuid_jeu_pied = placement_jeu_pied.uuid_jeu_pied
            AND jeu_pied.uuid_match = %s
            """),
            (
                str(uuid_match),
                str(uuid_match)
            )
        )
        
        # 10.1 Insérer chaque penalite dans la base (table penalite)
        for penalite in penalite_instances:
            # Si mitemps n'est pas vide, on concatène mitemps et l'ID de l'instance
            if mitemps:
                combined_id = f"{mitemps}_{penalite.get('ID')}"
                uuid_penalite = generer_uuid_sequence(uuid_match, combined_id)
            else:
                uuid_penalite = generer_uuid_sequence(uuid_match, penalite.get("ID"))
            cursor.execute(
                sql.SQL("""
                    INSERT INTO public.penalite (
                        uuid_penalite, equipe, origine_faute,timestamp_debut_penalite,timestamp_fin_penalite,x_penalite, y_penalite,zone_penalite,uuid_match
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s,%s)
                    
                """),
                (
                    str(uuid_penalite),
                    penalite.get("equipe"),
                    penalite.get("origine_faute"),
                    penalite.get("start"),
                    penalite.get("end"),
                    penalite.get("Coordinate unique x"),
                    penalite.get("Coordinate unique y"),
                    penalite.get("zone"),
                    str(uuid_match)
                )
            )
        # 10.2 correction des coordonnées des penalite  
        cursor.execute(
        sql.SQL("""
            with placement_penalite as 
            (select penalite.*
                    ,CASE WHEN penalite.equipe = match.equipe_domicile then placement_equipe_domicile else placement_equipe_exterieur end placement_equipe
            from public.penalite
            inner join public.match on (penalite.uuid_match = match.uuid_match)
            where match.uuid_match = %s)

            UPDATE public.penalite set 
            --x_penalite = case placement_equipe when 'G' then placement_penalite.x_penalite else 100 - placement_penalite.x_penalite end
            x_penalite = case placement_equipe when 'G' then placement_penalite.x_penalite else placement_penalite.x_penalite end
            ,y_penalite = case placement_equipe when 'G' then 70 - placement_penalite.y_penalite else placement_penalite.y_penalite end
            FROM placement_penalite 
            WHERE penalite.uuid_penalite = placement_penalite.uuid_penalite
            AND penalite.uuid_match = %s
            """),
            (
                str(uuid_match),
                str(uuid_match)
            )
        )
        
        # 11 Insérer chaque essai dans la base (table essai)
        for essai in essai_instances:
            # Si mitemps n'est pas vide, on concatène mitemps et l'ID de l'instance
            if mitemps:
                combined_id = f"{mitemps}_{essai.get('ID')}"
                uuid_essai = generer_uuid_sequence(uuid_match, combined_id)
            else:
                uuid_essai = generer_uuid_sequence(uuid_match, essai.get("ID"))
            cursor.execute(
                sql.SQL("""
                    INSERT INTO public.essai (
                        uuid_essai, equipe, resultat_essai,timestamp_debut_essai,timestamp_fin_essai,x_essai, y_essai,zone_essai,uuid_match
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s,%s)
                    ;
                """),
                (
                    str(uuid_essai),
                    essai.get("equipe"),
                    essai.get("resultat"),
                    essai.get("start"),
                    essai.get("end"),
                    essai.get("Coordinate unique x"),
                    essai.get("Coordinate unique y"),
                    essai.get("zone"),
                    str(uuid_match)
                )
            )
        
        #12.1 Insérer chaque ruck dans la base (table ruck)
        for ruck in ruck_instances:
            # Si mitemps n'est pas vide, on concatène mitemps et l'ID de l'instance
            if mitemps:
                combined_id = f"{mitemps}_{ruck.get('ID')}"
                uuid_ruck = generer_uuid_sequence(uuid_match, combined_id)
            else:
                uuid_ruck = generer_uuid_sequence(uuid_match, ruck.get("ID"))
            cursor.execute(
                sql.SQL("""
                    INSERT INTO public.ruck (
                        uuid_ruck, uuid_match, uuid_possession, duree_ruck, x_ruck, y_ruck, resultat_ruck, sens_sortie_ruck,contest_ruck,situation_avant_ruck, timestamp_debut_ruck, timestamp_fin_ruck,equipe,joueuse
                    )
                    VALUES (%s, %s, null, %s, %s, %s, %s, null, %s, %s,%s, %s,%s,%s)
                    ;
                """),
                (
                    str(uuid_ruck),
                    str(uuid_match),
                    ruck.get("duree_ruck"),
                    ruck.get("Coordinate unique x"),
                    ruck.get("Coordinate unique y"),
                    ruck.get("resultat"),
                    ruck.get("contest_ruck"),
                    ruck.get("situation_avant_ruck"),
                    ruck.get("start"),
                    ruck.get("end"),
                    ruck.get("equipe"),
                    ruck.get("joueuse")
                )
            )
        
        # 12.2 correction des coordonnées des rucks  
        cursor.execute(
        sql.SQL("""
            with placement_ruck as 
            (select ruck.*
                    ,CASE WHEN ruck.equipe = match.equipe_domicile then placement_equipe_domicile else placement_equipe_exterieur end placement_equipe
            from    public.ruck
            inner join public.match on (ruck.uuid_match = match.uuid_match)
            where match.uuid_match = %s)

            UPDATE public.ruck 
                set --x_ruck = case placement_equipe when 'G' then placement_ruck.x_ruck else 100 - placement_ruck.x_ruck end,
                x_ruck = case placement_equipe when 'G' then placement_ruck.x_ruck else placement_ruck.x_ruck end,
                y_ruck = case placement_equipe when 'G' then 70 - placement_ruck.y_ruck else placement_ruck.y_ruck end
            FROM placement_ruck 
            WHERE ruck.uuid_ruck = placement_ruck.uuid_ruck
            AND ruck.uuid_match = %s
            """),
            (
                str(uuid_match),
                str(uuid_match)
            )
        )
        
        #13 Insérer chaque renvoi_embut dans la base (table renvoi_embut)
        for renvoi_embut in renvoi_embut_instances:
            # Si mitemps n'est pas vide, on concatène mitemps et l'ID de l'instance
            if mitemps:
                combined_id = f"{mitemps}_{renvoi_embut.get('ID')}"
                uuid_renvoi_embut = generer_uuid_sequence(uuid_match, combined_id)
            else:
                uuid_renvoi_embut = generer_uuid_sequence(uuid_match, renvoi_embut.get("ID"))
            cursor.execute(
                sql.SQL("""
                    INSERT INTO public.renvoi_embut (
                        uuid_renvoi_embut, equipe, resultat_renvoi_embut, timestamp_debut_renvoi_embut,timestamp_fin_renvoi_embut, x_renvoi_embut, y_renvoi_embut, zone_renvoi_embut,uuid_match
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s )
                    ;
                """),
                (
                    str(uuid_renvoi_embut),
                    renvoi_embut.get("equipe"),
                    renvoi_embut.get("resultat"),
                    renvoi_embut.get("start"),
                    renvoi_embut.get("end"),
                    renvoi_embut.get("Coordinate unique x"),
                    renvoi_embut.get("Coordinate unique y"),
                    renvoi_embut.get("zone"),
                    str(uuid_match)
                )
            )

        #14 Insérer chaque renvoi_22 dans la base (table renvoi_22)
        for renvoi_22 in renvoi_22_instances:
            # Si mitemps n'est pas vide, on concatène mitemps et l'ID de l'instance
            if mitemps:
                combined_id = f"{mitemps}_{renvoi_22.get('ID')}"
                uuid_renvoi_22 = generer_uuid_sequence(uuid_match, combined_id)
            else:
                uuid_renvoi_22 = generer_uuid_sequence(uuid_match, renvoi_22.get("ID"))
            cursor.execute(
                sql.SQL("""
                    INSERT INTO public.renvoi_22 (
                        uuid_renvoi_22, equipe, resultat_renvoi_22, timestamp_debut_renvoi_22,timestamp_fin_renvoi_22, x_renvoi_22, y_renvoi_22, zone_renvoi_22,uuid_match
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s )
                    ;
                """),
                (
                    str(uuid_renvoi_22),
                    renvoi_22.get("equipe"),
                    renvoi_22.get("resultat"),
                    renvoi_22.get("start"),
                    renvoi_22.get("end"),
                    renvoi_22.get("Coordinate unique x"),
                    renvoi_22.get("Coordinate unique y"),
                    renvoi_22.get("zone"),
                    str(uuid_match)
                )
            )
        
        # 14.1 Insérer chaque jeu à la main dans la base (table jeu_mains)
        for jeu_main in jeu_mains_instances:
            # Si mitemps n'est pas vide, on concatène mitemps et l'ID de l'instance
            if mitemps:
                combined_id = f"{mitemps}_{jeu_main.get('ID')}"
                uuid_jeu_main = generer_uuid_sequence(uuid_match, combined_id)
            else:
                uuid_jeu_main = generer_uuid_sequence(uuid_match, jeu_main.get("ID"))
            cursor.execute(
                sql.SQL("""
                    INSERT INTO public.jeu_main (
                          uuid_jeu_main, equipe, resultat_jeu_main, timestamp_debut_jeu_main,timestamp_fin_jeu_main,type_jeu_main,uuid_match
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    ;
                """),
                (
                    str(uuid_jeu_main),
                    jeu_main.get("equipe"),
                    jeu_main.get("resultat"),
                    jeu_main.get("start"),
                    jeu_main.get("end"),
                    jeu_main.get("type_jeu_main"),
                    str(uuid_match)
                )
            )
        
        # 13.1 Insérer chaque possessions dans la base (table possession)
        nb_possession_inseree = 0
        nb_possession_erreur = 0
        duree_possession = 0
        for possession in possession_instances:
            try:
                # Si mitemps n'est pas vide, on concatène mitemps et l'ID de l'instance
                if mitemps:
                    combined_id = f"{mitemps}_{possession.get('ID')}"
                    uuid_possession = generer_uuid_sequence(uuid_match, combined_id)
                else:
                    uuid_possession = generer_uuid_sequence(uuid_match, possession.get("ID"))
                
                duree_possession = int(possession.get("end")) - int(possession.get("start"))
                
                cursor.execute(
                    sql.SQL("""
                        INSERT INTO public.possession (
                            uuid_possession, id_sequence,nom_equipe,type_debut_possession,type_fin_possession,timestamp_debut_possession,timestamp_fin_possession,x_debut_possession,y_debut_possession,zone_debut_possession,x_fin_possession,y_fin_possession,zone_fin_possession,duree_possession,gain_perte_terrain,uuid_match,nbr_ruck,ordre_possession,detail_fin_possession
                        )
                        VALUES (%s, null, %s, null, null, %s, %s, null, null, null, null, null, null, %s, null,%s,null,%s,null)
                        ;
                    """),
                    (
                        str(uuid_possession),
                        possession.get("equipe"),
                        possession.get("start"),
                        possession.get("end"),
                        duree_possession,
                        str(uuid_match),
                        possession.get("ordre_possession")
                    )
                )
                nb_possession_inseree += 1

            except psycopg2.errors.IntegrityError as e:
                conn.rollback()
                print(f"❌ Erreur d'intégrité pour possession ID {possession.get('ID')}: {e}")
                nb_possession_erreur += 1

            except psycopg2.errors.DataError as e:
                conn.rollback()
                print(f"❌ Erreur de données pour possession ID {possession.get('ID')}: {e}")
                nb_possession_erreur += 1

            except Exception as e:
                conn.rollback()
                print(f"❌ Erreur inattendue pour possession ID {possession.get('ID')}: {e}")
                nb_possession_erreur += 1

        # Validation globale à la fin de la boucle
        conn.commit()
        #print(f"✅ {nb_possession_inseree} possessions insérées avec succès.")
        #print(f"❌ {nb_possession_erreur} possessions en échec.")

        #update ruck pour récupérer l'id de la possession et calculer l'ordre des rucks dans la possession
        cursor.execute( 
            sql.SQL("""
                update public.ruck
                set uuid_possession = ruck_possession.uuid_possession,
				ordre_ruck = ruck_possession.ordre_ruck
                from
                (select 	ruck.uuid_ruck,
                            possession.uuid_possession,
				 			rank() over (partition by possession.uuid_possession order by ruck.timestamp_debut_ruck) ordre_ruck
                from  		public.ruck 
                inner join 	public.possession on (ruck.uuid_match = possession.uuid_match and ruck.timestamp_fin_ruck between possession.timestamp_debut_possession and possession.timestamp_fin_possession)
                where 		ruck.uuid_match = %s
                ) ruck_possession
                where ruck.uuid_ruck = ruck_possession.uuid_ruck
            """),
            (
                str(uuid_match),
            )
        )
        
        #update possession pour récupérer le nombre de ruck dans la possession
        cursor.execute( 
            sql.SQL("""
                update public.possession
                set nbr_ruck = ruck_possession.nbr_ruck
                from
                (select 	possession.uuid_possession,
				 			count(*) nbr_ruck
                from  		public.ruck 
                inner join 	public.possession on (ruck.uuid_match = possession.uuid_match and ruck.timestamp_fin_ruck between possession.timestamp_debut_possession and possession.timestamp_fin_possession)
                where 		ruck.uuid_match = %s
                group by possession.uuid_possession
                ) ruck_possession
                where possession.uuid_possession = ruck_possession.uuid_possession
            """),
            (
                str(uuid_match),
            )
        )

        #update debut coup_envoi
        cursor.execute(
            sql.SQL("""
                update public.possession 
                set type_debut_possession = coup_envoi.type_debut_possession,
                x_debut_possession = coup_envoi.x_debut_possession,
                y_debut_possession = coup_envoi.y_debut_possession
                from (select uuid_possession
                            ,id_sequence
                            ,coup_envoi.equipe nom_equipe
                            ,'coup_envoi' type_debut_possession
                            ,type_fin_possession
                            ,possession.timestamp_debut_possession
                            ,timestamp_fin_possession
                            ,coup_envoi.x_coup_envoi x_debut_possession
                            ,coup_envoi.y_coup_envoi y_debut_possession
                            ,zone_debut_possession
                            ,x_fin_possession
                            ,y_fin_possession
                            ,zone_fin_possession
                            ,duree_possession
                            ,gain_perte_terrain
                            ,possession.uuid_match 
                from 		public.possession
                inner join 	public.coup_envoi on (possession.uuid_match = coup_envoi.uuid_match and possession.timestamp_debut_possession = coup_envoi.timestamp_debut_coup_envoi)
                inner join 	public.match on (possession.uuid_match = match.uuid_match)
                where 		match.uuid_match = %s) coup_envoi
                where 		possession.uuid_possession = coup_envoi.uuid_possession
            """),
            (
                str(uuid_match),
            )
        )
        
        #update debut renvoi_embut
        cursor.execute(
            sql.SQL("""
                update public.possession 
                set type_debut_possession = renvoi_embut.type_debut_possession,
                x_debut_possession = renvoi_embut.x_debut_possession,
                y_debut_possession = renvoi_embut.y_debut_possession
                from (select uuid_possession
                            ,id_sequence
                            ,renvoi_embut.equipe nom_equipe
                            ,'renvoi_embut' type_debut_possession
                            ,type_fin_possession
                            ,possession.timestamp_debut_possession
                            ,timestamp_fin_possession
                            ,renvoi_embut.x_renvoi_embut x_debut_possession
                            ,renvoi_embut.y_renvoi_embut y_debut_possession
                            ,zone_debut_possession
                            ,x_fin_possession
                            ,y_fin_possession
                            ,zone_fin_possession
                            ,duree_possession
                            ,gain_perte_terrain
                            ,possession.uuid_match 
                from 		public.possession
                inner join 	public.renvoi_embut on (possession.uuid_match = renvoi_embut.uuid_match and possession.timestamp_debut_possession = renvoi_embut.timestamp_debut_renvoi_embut)
                inner join 	public.match on (possession.uuid_match = match.uuid_match)
                where 		match.uuid_match = %s) renvoi_embut
                where 		possession.uuid_possession = renvoi_embut.uuid_possession
            """),
            (
                str(uuid_match),
            )
        )

        #update debut renvoi_22
        cursor.execute(
            sql.SQL("""
                update public.possession 
                set type_debut_possession = renvoi_22.type_debut_possession,
                x_debut_possession = renvoi_22.x_debut_possession,
                y_debut_possession = renvoi_22.y_debut_possession
                from (select uuid_possession
                            ,id_sequence
                            ,renvoi_22.equipe nom_equipe
                            ,'renvoi_22' type_debut_possession
                            ,type_fin_possession
                            ,possession.timestamp_debut_possession
                            ,timestamp_fin_possession
                            ,renvoi_22.x_renvoi_22 x_debut_possession
                            ,renvoi_22.y_renvoi_22 y_debut_possession
                            ,zone_debut_possession
                            ,x_fin_possession
                            ,y_fin_possession
                            ,zone_fin_possession
                            ,duree_possession
                            ,gain_perte_terrain
                            ,possession.uuid_match 
                from 		public.possession
                inner join 	public.renvoi_22 on (possession.uuid_match = renvoi_22.uuid_match and possession.timestamp_debut_possession = renvoi_22.timestamp_debut_renvoi_22)
                inner join 	public.match on (possession.uuid_match = match.uuid_match)
                where 		match.uuid_match = %s) renvoi_22
                where 		possession.uuid_possession = renvoi_22.uuid_possession
            """),
            (
                str(uuid_match),
            )
        )

        #update debut touche
        cursor.execute(
            sql.SQL("""
                update public.possession 
                set type_debut_possession = touche.type_debut_possession,
                x_debut_possession = touche.x_debut_possession,
                y_debut_possession = touche.y_debut_possession
                from (select uuid_possession
                            ,id_sequence
                            ,touche.equipe nom_equipe
                            ,'touche' type_debut_possession
                            ,type_fin_possession
                            ,possession.timestamp_debut_possession
                            ,timestamp_fin_possession
                            ,touche.x_touche x_debut_possession
                            ,touche.y_touche y_debut_possession
                            ,zone_debut_possession
                            ,x_fin_possession
                            ,y_fin_possession
                            ,zone_fin_possession
                            ,duree_possession
                            ,gain_perte_terrain
                            ,possession.uuid_match 
                from 		public.possession
                inner join 	public.touche on (possession.uuid_match = touche.uuid_match and possession.timestamp_debut_possession = touche.timestamp_debut_touche)
                inner join 	public.match on (possession.uuid_match = match.uuid_match)
                where 		match.uuid_match = %s) touche
                where 		possession.uuid_possession = touche.uuid_possession
            """),
            (
                str(uuid_match),
            )
        )

        #update debut melee
        cursor.execute(
            sql.SQL("""
                update public.possession 
                set type_debut_possession = melee.type_debut_possession,
                x_debut_possession = melee.x_debut_possession,
                y_debut_possession = melee.y_debut_possession
                from (select uuid_possession
                            ,id_sequence
                            ,melee.equipe nom_equipe
                            ,'melee' type_debut_possession
                            ,type_fin_possession
                            ,possession.timestamp_debut_possession
                            ,timestamp_fin_possession
                            ,melee.x_melee x_debut_possession
                            ,melee.y_melee y_debut_possession
                            ,zone_debut_possession
                            ,x_fin_possession
                            ,y_fin_possession
                            ,zone_fin_possession
                            ,duree_possession
                            ,gain_perte_terrain
                            ,possession.uuid_match 
                from 		public.possession
                inner join 	public.melee on (possession.uuid_match = melee.uuid_match and possession.timestamp_debut_possession = melee.timestamp_debut_melee)
                inner join 	public.match on (possession.uuid_match = match.uuid_match)
                where 		match.uuid_match = %s) melee
                where 		possession.uuid_possession = melee.uuid_possession
            """),
            (
                str(uuid_match),
            )
        )

        #update debut jeu_pied dans le cas d'une penalité jouée au pied
        cursor.execute(
            sql.SQL("""
                update public.possession 
                set type_debut_possession = jeu_pied.type_debut_possession,
                x_debut_possession = jeu_pied.x_debut_possession,
                y_debut_possession = jeu_pied.y_debut_possession
                from (select uuid_possession
                            ,id_sequence
                            ,jeu_pied.equipe nom_equipe
                            ,'pénalité tapée en touche' type_debut_possession
                            ,type_fin_possession
                            ,possession.timestamp_debut_possession
                            ,timestamp_fin_possession
                            ,jeu_pied.x_debut_jeu_pied x_debut_possession
                            ,jeu_pied.y_debut_jeu_pied y_debut_possession
                            ,zone_debut_possession
                            ,x_fin_possession
                            ,y_fin_possession
                            ,zone_fin_possession
                            ,duree_possession
                            ,gain_perte_terrain
                            ,possession.uuid_match 
                from 		public.possession
                inner join 	public.jeu_pied on (possession.uuid_match = jeu_pied.uuid_match and possession.timestamp_debut_possession = jeu_pied.timestamp_debut_jeu_pied)
                inner join 	public.match on (possession.uuid_match = match.uuid_match)
                where 		match.uuid_match = %s) jeu_pied
                where 		possession.uuid_possession = jeu_pied.uuid_possession
            """),
            (
                str(uuid_match),
            )
        )
        
        #update debut jeu_main
        cursor.execute(
            sql.SQL("""
                update public.possession 
                set type_debut_possession = jeu_main.type_debut_possession
                from (select uuid_possession
                            ,id_sequence
                            ,jeu_main.equipe nom_equipe
                            ,'pénalité jouée à la main' type_debut_possession
                            ,type_fin_possession
                            ,possession.timestamp_debut_possession
                            ,timestamp_fin_possession
                            ,zone_debut_possession
                            ,x_fin_possession
                            ,y_fin_possession
                            ,zone_fin_possession
                            ,duree_possession
                            ,gain_perte_terrain
                            ,possession.uuid_match 
                from 		public.possession
                inner join 	public.jeu_main on (possession.uuid_match = jeu_main.uuid_match and possession.timestamp_debut_possession = jeu_main.timestamp_debut_jeu_main)
                inner join 	public.match on (possession.uuid_match = match.uuid_match)
                where 		match.uuid_match = %s) jeu_main
                where 		possession.uuid_possession = jeu_main.uuid_possession
            """),
            (
                str(uuid_match),
            )
        )

        #update fin ballon perdu
        cursor.execute(
            sql.SQL("""
                update public.possession 
                set type_fin_possession = ballon_perdu.type_fin_possession,
                detail_fin_possession = ballon_perdu.detail_fin_possession,
                x_fin_possession = ballon_perdu.x_fin_possession,
                y_fin_possession = ballon_perdu.y_fin_possession
                from (select possession.uuid_possession
                            ,possession.id_sequence
                            ,ballon_perdu.equipe nom_equipe
                            ,possession.type_debut_possession
                            ,'ballon perdu' type_fin_possession
                            ,concat('ballon_perdu-',ballon_perdu.resultat_ballon_perdu) detail_fin_possession
                            ,possession.timestamp_debut_possession
                            ,possession.timestamp_fin_possession
                            ,possession.x_debut_possession
                            ,possession.y_debut_possession
                            ,possession.zone_debut_possession
                            ,ballon_perdu.x_ballon_perdu x_fin_possession
                            ,ballon_perdu.y_ballon_perdu y_fin_possession
                            ,possession.zone_fin_possession
                            ,possession.duree_possession
                            ,possession.gain_perte_terrain
                            ,possession.uuid_match 
                from 		public.possession
                inner join 	public.ballon_perdu on (possession.uuid_match = ballon_perdu.uuid_match and possession.timestamp_fin_possession = ballon_perdu.timestamp_fin_ballon_perdu)
                inner join 	public.match on (possession.uuid_match = match.uuid_match)
                where 		match.uuid_match = %s) ballon_perdu
                where 		possession.uuid_possession = ballon_perdu.uuid_possession
            """),
            (
                str(uuid_match),
            )
        )
                
        #update fin penalite
        cursor.execute(
            sql.SQL("""
                update public.possession 
                set type_fin_possession = penalite.type_fin_possession,
                detail_fin_possession = penalite.detail_fin_possession,
                x_fin_possession = penalite.x_fin_possession,
                y_fin_possession = penalite.y_fin_possession
                from (select uuid_possession
                            ,id_sequence
                            ,penalite.equipe nom_equipe
                            ,type_debut_possession
                            ,case when penalite.equipe = possession.nom_equipe then 'penalite concédée' else 'penalite obtenue' end type_fin_possession
                            ,penalite.origine_faute detail_fin_possession
                            ,possession.timestamp_debut_possession
                            ,possession.timestamp_fin_possession
                            ,x_debut_possession
                            ,y_debut_possession
                            ,zone_debut_possession
                            ,case when penalite.equipe = possession.nom_equipe then penalite.x_penalite else 100 -penalite.x_penalite end x_fin_possession
                            ,penalite.y_penalite y_fin_possession
                            ,zone_fin_possession
                            ,duree_possession
                            ,gain_perte_terrain
                            ,possession.uuid_match 
                from 		public.possession
                inner join 	public.penalite on (possession.uuid_match = penalite.uuid_match and possession.timestamp_fin_possession = penalite.timestamp_fin_penalite)
                inner join 	public.match on (possession.uuid_match = match.uuid_match)
                where 		match.uuid_match = %s) penalite
                where 		possession.uuid_possession = penalite.uuid_possession
            """),
            (
                str(uuid_match),
            )
        )
        
        #update fin essai
        cursor.execute(
            sql.SQL("""
                update public.possession 
                set 
                type_fin_possession = essai.type_fin_possession,
                detail_fin_possession = essai.detail_fin_possession,
                x_fin_possession = essai.x_fin_possession,
                y_fin_possession = essai.y_fin_possession
                from (select uuid_possession
                            ,id_sequence
                            ,essai.equipe nom_equipe
                            ,type_debut_possession
                            ,'essai' type_fin_possession
                            ,'essai' detail_fin_possession
                            ,possession.timestamp_debut_possession
                            ,possession.timestamp_fin_possession
                            ,x_debut_possession
                            ,y_debut_possession
                            ,zone_debut_possession
                            ,essai.x_essai x_fin_possession
                            ,essai.y_essai y_fin_possession
                            ,zone_fin_possession
                            ,duree_possession
                            ,gain_perte_terrain
                            ,possession.uuid_match 
                from 		public.possession
                inner join 	public.essai on (possession.uuid_match = essai.uuid_match and possession.timestamp_fin_possession = essai.timestamp_fin_essai)
                inner join 	public.match on (possession.uuid_match = match.uuid_match)
                where 		match.uuid_match = %s) essai
                where 		possession.uuid_possession = essai.uuid_possession
            """),
            (
                str(uuid_match),
            )
        )

        #update fin jeu_pied
        cursor.execute(
            sql.SQL("""
                update public.possession 
                set type_fin_possession = jeu_pied.type_fin_possession,
                x_fin_possession = jeu_pied.x_fin_possession,
                y_fin_possession = jeu_pied.y_fin_possession
                from (select uuid_possession
                            ,id_sequence
                            ,jeu_pied.equipe nom_equipe
                            ,type_debut_possession
                            ,'jeu_pied' type_fin_possession
                            ,possession.timestamp_debut_possession
                            ,possession.timestamp_fin_possession
                            ,x_debut_possession
                            ,y_debut_possession
                            ,zone_debut_possession
                            ,jeu_pied.x_fin_jeu_pied x_fin_possession
                            ,jeu_pied.y_fin_jeu_pied y_fin_possession
                            ,zone_fin_possession
                            ,duree_possession
                            ,gain_perte_terrain
                            ,possession.uuid_match 
                from 		public.possession
                inner join 	public.jeu_pied on (possession.uuid_match = jeu_pied.uuid_match and possession.timestamp_fin_possession = jeu_pied.timestamp_fin_jeu_pied)
                inner join 	public.match on (possession.uuid_match = match.uuid_match)
                where 		match.uuid_match = %s) jeu_pied
                where 		possession.uuid_possession = jeu_pied.uuid_possession
            """),
            (
                str(uuid_match),
            )
        )
        
        #update debut suite jeu_pied
        cursor.execute(
            sql.SQL("""
                with possession_ordonnees as (
                select 	uuid_possession,
                        lag(uuid_possession) over (order by timestamp_debut_possession) uuid_possession_prec,
                        lead(uuid_possession) over (order by timestamp_debut_possession) uuid_possession_suiv
                    from possession 
                    where uuid_match = %s
                order by timestamp_debut_possession)

                update public.possession 
                set type_debut_possession = post_jeu_pied.type_debut_possession,
                x_debut_possession = post_jeu_pied.x_debut_possession,
                y_debut_possession = post_jeu_pied.y_debut_possession
                from (select possession.uuid_possession
                            ,possession.id_sequence
                            ,possession.nom_equipe
                            ,'reception jeu_pied' type_debut_possession
                            ,possession.type_fin_possession
                            ,possession.timestamp_debut_possession
                            ,possession.timestamp_fin_possession
                            ,100 - possession_prec.x_fin_possession as x_debut_possession
                            ,possession_prec.y_fin_possession y_debut_possession 
                            ,possession.zone_debut_possession
                            ,possession.x_fin_possession
                            ,possession.y_fin_possession
                            ,possession.zone_fin_possession
                            ,possession.duree_possession
                            ,possession.gain_perte_terrain
                            ,possession.uuid_match 
                from 		public.possession
                inner join 	public.match on (possession.uuid_match = match.uuid_match)
				inner join 	possession_ordonnees on (possession.uuid_possession = possession_ordonnees.uuid_possession)
				inner join  public.possession possession_prec on (possession_ordonnees.uuid_possession_prec = possession_prec.uuid_possession )
                where 		match.uuid_match = %s
				and 		possession_prec.type_fin_possession = 'jeu_pied'
                and         possession.type_debut_possession is null) post_jeu_pied
                where 		possession.uuid_possession = post_jeu_pied.uuid_possession
            """),
            (
                str(uuid_match),
                str(uuid_match),
            )
        )

        #update debut suite ballon perdu
        cursor.execute(
            sql.SQL("""
                with possession_ordonnees as (
                select 	uuid_possession,
                        lag(uuid_possession) over (order by timestamp_debut_possession) uuid_possession_prec,
                        lead(uuid_possession) over (order by timestamp_debut_possession) uuid_possession_suiv
                    from possession 
                    where uuid_match = %s
                order by timestamp_debut_possession)

                update public.possession 
                    set type_debut_possession = post_ballon_perdu.type_debut_possession,
                    x_debut_possession = post_ballon_perdu.x_fin_possession,
                    y_debut_possession = post_ballon_perdu.y_fin_possession
                    from (
                        select possession.uuid_possession
                            ,possession.id_sequence
                            ,possession.nom_equipe
                            ,'turnover' type_debut_possession
                            ,possession.type_fin_possession
                            ,possession.timestamp_debut_possession
                            ,possession.timestamp_fin_possession
                            ,possession_prec.x_fin_possession x_debut_possession 
                            ,possession_prec.y_fin_possession y_debut_possession 
                            ,possession.zone_debut_possession
                            ,possession.x_fin_possession
                            ,possession.y_fin_possession
                            ,possession.zone_fin_possession
                            ,possession.duree_possession
                            ,possession.gain_perte_terrain
                            ,possession.uuid_match 
                        from 		public.possession
                        inner join 	public.match on (possession.uuid_match = match.uuid_match)
                        inner join 	possession_ordonnees on (possession.uuid_possession = possession_ordonnees.uuid_possession)
                        inner join  public.possession possession_prec on (possession_ordonnees.uuid_possession_prec = possession_prec.uuid_possession )
                        where 		match.uuid_match = %s
                        and 		left(possession_prec.type_fin_possession,12) = 'ballon_perdu'
                        and         possession.type_debut_possession is null) post_ballon_perdu
                where 	possession.uuid_possession = post_ballon_perdu.uuid_possession
            """),
            (
                str(uuid_match),
                str(uuid_match)
            )
        )

        #update debut suite penalite
        cursor.execute(
            sql.SQL("""
                with possession_ordonnees as (
                select 	uuid_possession,
                        lag(uuid_possession) over (order by timestamp_debut_possession) uuid_possession_prec,
                        lead(uuid_possession) over (order by timestamp_debut_possession) uuid_possession_suiv
                    from possession 
                    where uuid_match = %s
                order by timestamp_debut_possession)

                update public.possession 
                    set type_debut_possession = post_penalite.type_debut_possession,
                    x_debut_possession = post_penalite.x_fin_possession,
                    y_debut_possession = post_penalite.y_fin_possession
                    from (
                        select possession.uuid_possession
                            ,possession.id_sequence
                            ,possession.nom_equipe
                            ,'penalite' type_debut_possession
                            ,possession.type_fin_possession
                            ,possession.timestamp_debut_possession
                            ,possession.timestamp_fin_possession
                            ,possession_prec.x_fin_possession x_debut_possession 
                            ,possession_prec.y_fin_possession y_debut_possession 
                            ,possession.zone_debut_possession
                            ,possession.x_fin_possession
                            ,possession.y_fin_possession
                            ,possession.zone_fin_possession
                            ,possession.duree_possession
                            ,possession.gain_perte_terrain
                            ,possession.uuid_match 
                        from 		public.possession
                        inner join 	public.match on (possession.uuid_match = match.uuid_match)
                        inner join 	possession_ordonnees on (possession.uuid_possession = possession_ordonnees.uuid_possession)
                        inner join  public.possession possession_prec on (possession_ordonnees.uuid_possession_prec = possession_prec.uuid_possession )
                        where 		match.uuid_match = %s
                        and 		left(possession_prec.type_fin_possession,8) = 'penalite'
                        and         possession.type_debut_possession is null) post_penalite
                where 	possession.uuid_possession = post_penalite.uuid_possession
            """),
            (
                str(uuid_match),
                str(uuid_match)
            )
        )

        conn.commit()
        print(f"✅ Fichier {chemin_fichier} importé avec succès !")

        # Découper le MP4 associé en utilisant les timestamps de possession.
        # Si les timestamps XML sont en millisecondes, remplacer 1 par 1000.
        try:
            decouper_video_par_possession(
                chemin_fichier,
                uuid_match,
                mitemps,
                possession_instances,
                diviseur_timestamp=1,
            )
        except Exception as e:
            print(f"❌ Échec du découpage vidéo pour {chemin_fichier}: {e}")

    except Exception as e:
        conn.rollback()
        print(f"❌ Erreur pour {chemin_fichier}: {e}")
    
# 5. suppression de la journée puis Parcours des fichiers
with get_db_connection() as conn:
    # Supprimer les données de la journée
    cursor = conn.cursor()
    #delete match et toutes les données associées (instance, sequence, melee, touche, coup_envoi, ballon_perdu, jeu_pied, penalite, essai) pour la journée et la saison donnée
    #delete instance
    cursor.execute(
        sql.SQL("""
            DELETE FROM public.instance
            WHERE uuid_match IN (
                SELECT uuid_match
                FROM public.match
                WHERE saison = %s AND journee = %s
            )
        """),
        (saison, journee)
    )
    #delete sequence
    cursor.execute(
        sql.SQL("""
            DELETE FROM public.sequence
            WHERE uuid_match IN (
                SELECT uuid_match
                FROM public.match
                WHERE saison = %s AND journee = %s
            )
        """),
        (saison, journee)
    )
    #delete melee
    cursor.execute(
        sql.SQL("""
            DELETE FROM public.melee
            WHERE uuid_match IN (
                SELECT uuid_match
                FROM public.match
                WHERE saison = %s AND journee = %s
            )
        """),
        (saison, journee)
    )
    #delete touche
    cursor.execute(
        sql.SQL("""
            DELETE FROM public.touche
            WHERE uuid_match IN (
                SELECT uuid_match
                FROM public.match
                WHERE saison = %s AND journee = %s
            )
        """),
        (saison, journee)
    )
    #delete coup_envoi
    cursor.execute(
        sql.SQL("""
            DELETE FROM public.coup_envoi
            WHERE uuid_match IN (
                SELECT uuid_match
                FROM public.match
                WHERE saison = %s AND journee = %s
            )
        """),
        (saison, journee)
    )
    #delete ballon_perdu
    cursor.execute(
        sql.SQL("""
            DELETE FROM public.ballon_perdu            
            WHERE uuid_match IN (
                SELECT uuid_match
                FROM public.match
                WHERE saison = %s AND journee = %s
            )
        """),
        (saison, journee)
    )
    #delete jeu_pied
    cursor.execute(
        sql.SQL("""
            DELETE FROM public.jeu_pied
            WHERE uuid_match IN (
                SELECT uuid_match
                FROM public.match
                WHERE saison = %s AND journee = %s
            )
        """),
        (saison, journee)
    )
    #delete penalite
    cursor.execute(
        sql.SQL("""
            DELETE FROM public.penalite
            WHERE uuid_match IN (
                SELECT uuid_match
                FROM public.match
                WHERE saison = %s AND journee = %s
            )
        """),
        (saison, journee)
    )
    #delete essai
    cursor.execute(
        sql.SQL("""
            DELETE FROM public.essai
            WHERE uuid_match IN (
                SELECT uuid_match
                FROM public.match
                WHERE saison = %s AND journee = %s
            )
        """),
        (saison, journee)
    )

    #delete ruck
    cursor.execute(
        sql.SQL("""
            DELETE FROM public.ruck
            WHERE uuid_match IN (
                SELECT uuid_match
                FROM public.match
                WHERE saison = %s AND journee = %s
            )
        """),
        (saison, journee)
    )
    #delete renvoi_embut
    cursor.execute(
        sql.SQL("""
            DELETE FROM public.renvoi_embut
            WHERE uuid_match IN (
                SELECT uuid_match
                FROM public.match
                WHERE saison = %s AND journee = %s
            )
        """),
        (saison, journee)
    )
    #delete renvoi_22
    cursor.execute(
        sql.SQL("""
            DELETE FROM public.renvoi_22
            WHERE uuid_match IN (
                SELECT uuid_match
                FROM public.match
                WHERE saison = %s AND journee = %s
            )
        """),
        (saison, journee)
    )

    #delete possession
    cursor.execute(
        sql.SQL("""
            DELETE FROM public.possession
            WHERE uuid_match IN (
                SELECT uuid_match
                FROM public.match
                WHERE saison = %s AND journee = %s
            )
        """),
        (saison, journee)
    )

    #delete jeu_main
    cursor.execute(
        sql.SQL("""
            DELETE FROM public.jeu_main
            WHERE uuid_match IN (
                SELECT uuid_match
                FROM public.match
                WHERE saison = %s AND journee = %s
            )
        """),
        (saison, journee)
    )

    #delete match
    cursor.execute(
        sql.SQL("""
            DELETE FROM public.match
            WHERE uuid_match IN (
                SELECT uuid_match
                FROM public.match
                WHERE saison = %s AND journee = %s
            )
        """),
        (saison, journee)
    )

    conn.commit()

    for fichier in os.listdir(dossier_xml):
        if fichier.endswith(".xml"):
            chemin_fichier = os.path.join(dossier_xml, fichier)

            uuid_match = generer_uuid_match_depuis_nom_fichier(fichier)
            
            print(f"\nTraitement du fichier : {fichier}...")
            inserer_donnees_depuis_xml(chemin_fichier, conn, uuid_match)

print("\n✨ Import terminé !")
