with placement_touche as 
(select touche.*,
		CASE WHEN touche.equipe = match.equipe_domicile then placement_equipe_domicile else placement_equipe_exterieur end placement_equipe
from public.touche 
inner join public.match on (touche.uuid_fichier = match.uuid_match))

select 	placement_touche.*,
		case placement_equipe when 'D' then 100- x_touche else x_touche end,
		case placement_equipe when 'D' then y_touche else y_touche end 
from placement_touche
