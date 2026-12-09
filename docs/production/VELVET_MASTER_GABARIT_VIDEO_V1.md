# VELVET PASSPORT NOW — GABARIT MAÎTRE VIDÉO V1 (TOUS LES PARCOURS)

**Statut : règle transversale de fabrication, source unique du cadrage.** 11 novembre 2026. Applicable au STOP 04, au STOP 05 et aux **65 autres parcours** annoncés. Ce document et `velvet_gabarit_maitre.py` sont un **standard de production**, et **ne certifient pas rétroactivement les films existants**.

## 1. Contrat visuel obligatoire

- Sortie : **1920 × 1080, 25 images/s**. Image source originale intégrale ; aucun crop/cover/étirement, aucune extraction d'images d'un MP4 QA rejeté, aucune photographie IA.
- **Paroles audibles** : image/film en `contain` dans **1920 × 860**, bande sous-titres **1920 × 220** en dessous. Police **Inter SemiBold 72 px**, blanc, deux lignes maximum, temps calés sur l'**enregistrement effectivement entendu**. Pas de bande de 220 px vide pendant un commentaire non transcrit.
- **Plan réellement sans paroles ni sous-titre** : visuel `contain` dans **1920 × 1080**, aucune bande de sous-titres pré-réservée. La hauteur du plan reste stable pendant les pauses : ne pas alterner zoom/cadrage d'une seconde à l'autre.
- **Format historique 4:3** : bandes **latérales** normales, ratio et bords intacts. Pour les rares images ultra-panoramiques, une marge verticale est physiquement inévitable : elle doit être mesurée et justifiée, jamais comblée par une découpe.
- La **hauteur maximale utile** est choisie en calculant `min(largeur_zone/largeur_originale, hauteur_zone/hauteur_originale)`. Centrer; les marges latérales résiduelles sont neutres. Les bords d'origine sont conservés à 100 %.
- Film documentaire commenté : **son historique seul**, sans narration Velvet Passport superposée. Sous-titrer fidèlement le commentaire avant de réserver la bande dans une livraison définitive.

## 2. Séquence de fabrication réutilisable pour les 65 autres parcours

1. **INGEST** : intégrer les véritables images, photographies et films ; noter fichier original, source, droits, SHA-256, route/STOP/scène/plan. Ne jamais partir d'un ancien export QA.
2. **LOCK ÉDITORIAL** : texte exact, ordre des plans, médias approuvés, transitions et choix de timbre sans rouvrir les décisions déjà prises.
3. **LOCK AUDIO** : récupérer les WAV definitifs et originaux documentaires ; vérifier chaque phrase et l'absence de syllabes perdues.
4. **SYNC** : sous-titres SRT/ASS calés mot par mot sur la voix réelle; seulement alors déterminer les bornes absolues et locales des plans et du film.
5. **RENDU** : appliquer ce gabarit identique aux photos et aux films du STOP entier. Filtre FFmpeg `scale=...:force_original_aspect_ratio=decrease,pad=...` avec `mode=spoken`/`silent` ; jamais de crop.
6. **BARRIÈRE** : refuse final si une source manque, SHA invalide, texte/timing non validés, bande vide lors de paroles, photo coupée, source QA recyclée, audio d'archives remplacé ou droits non vérifiés.
7. **QA GLOBALE** : plan par plan puis film complet (audio, bordures, sous-titres, transitions), **visionnage sur téléphone**. `PASS_LOCK` seulement après cette vérification, jamais sur la seule base d'un décodage réussi.

## 3. Contrôle réel du STOP 04 — état au 11 novembre 2026

D'après la liste de montage éditoriale : **24 numéros de scène, S13 supprimée (23 actives), 30 plans prévus**, dont **12 médias source physiquement disponibles et identifiés par SHA** dans notre paquet source-first : **10 photographies et 2 extraits de documentaire 1944**. **18 plans n'ont pas leur fichier source original dans ce paquet** ; cela ne veut pas dire que les originaux n'existent pas ailleurs, mais ils ne sont pas encore des entrées exploitables. 

Les **12 cadres de contrôle** ont été rendus à la taille maximale dans le mode sous-titré, source entière et 0 coupe. Les **deux films de 1944** restent préservés avec leur son original ; leurs sous-titres historiques sont encore à compléter. Ce sont des **aperçus QA de cadrage, pas un MP4 continu**.

**S20 :** nouvelle voix native Chatterbox V3 **prise 1** retenue, ne pas la remplacer. Le rendu S20 isolé antérieur reste non validé sur le plan visuel (bande de sous-titres vide sur l'extrait commenté de 16 secondes). Le gabarit évite la répétition de ce défaut. Garder le fondu S20→S21 approuvé de 1,2 s.

**V6/V7 : rejetées comme sources de production**. Un diagnostic de leurs marges est permis, mais leurs images, leurs temps de sous-titres approximatifs et leur montage ne sont pas réutilisables. **Aucun nouveau MP4 FINAL du STOP04 n'est créé** par la mise en place du gabarit.

## 4. Mode d'emploi pour la prochaine production

- Code universel : `velvet_gabarit_maitre.py` (Python 3 + Pillow + FFmpeg/ffprobe).
- 65 autres parcours : copier le **schéma** du manifeste et renseigner uniquement les sources et décisions propres à chaque parcours, **sans copier les médias d'un autre itinéraire**.
- `python velvet_gabarit_maitre.py audit --manifest STOP04_MANIFEST_SOURCE_FIRST.json --root sources --output STOP04_AUDIT_GABARIT_MASTER.json` : retourne code **2** et refuse l'export si des preuves manquent.
- `python velvet_gabarit_maitre.py photo-qa --source photo-originale.jpg --output controle.jpg --mode spoken` : **aperçu technique** seulement, avec bande de contrôle explicitement indiquée comme non synchronisée.
- `python velvet_gabarit_maitre.py archive-qa --source film-1944.mp4 --at 1.5 --output controle.jpg --mode spoken` : contrôle image du film source. Son original préservé dans la source ; aperçu JPEG sans son.
- `python velvet_gabarit_maitre.py filter --mode spoken --srt SOUS_TITRES_VERIFIES.srt` : obtention du filtre FFmpeg qui conserve les proportions et insère la bande sous-titrée ; **ne pas utiliser un SRT estimé**.
- `python -m unittest -v test_gabarit_repo.py` : tests indépendants des médias, puis validation particulière à chaque STOP.

## 5. Gouvernance et anti-oubli

**Un seul gabarit technique global**, conservé dans le dépôt `velvet-passport-now` et dans Google Drive à la racine `Velvet Passport NOW`. **Un seul MASTER éditorial par parcours** : les 65 autres parcours réutilisent le moteur commun et leur propre manifeste, non 65 copies divergentes du code. Le MASTER `PARIS05_ACTIF_UNIQUE.md` porte le lien vers cette norme globale. Aucun fichier LOCK n'est écrasé par l'introduction de ce standard.


---

## 6. Directive universelle de contrôle qualité — LOCK du 8 décembre 2026

**Décision artistique approuvée par la direction le 8 décembre 2026.** Paris 05 est le banc d'essai de référence pour tous les parcours audiovisuels Velvet Passport, toutes destinations, en français et en anglais. La norme est obligatoire dès maintenant ; la conformité des rendus et l'implémentation intégrale des contrôles automatiques restent à démontrer. Les paramètres techniques des sections 1–5 restent applicables. En cas d'écart constaté dans un rendu QA, corriger le rendu, pas le standard sans approbation.

### 6.1 — Identité visuelle et continuité
- Même gabarit, fond cinématographique, cadrage, proportions, typographie et présentation d'un STOP à l'autre et d'une langue à l'autre. Respecter la zone image et la bande sous-titres séparées définies au §1 ; marge de respiration constante, aucun contact ni recouvrement du texte avec le visuel.
- Contrôler les portraits anciens : trame d'impression, jaunissement, contraste, lisibilité et netteté. Restaurer avec fidélité, sans inventer de traits ou de détails. Conserver l'original, tracer les opérations et l'approbation. Aucune photographie historique synthétique ; toute restauration assistée par IA doit être explicitement identifiée et validée, sans être présentée comme un original.
- Préserver le contexte photographique et les décors significatifs. Supprimer les fonds neutres blancs/gris seulement si le détourage améliore réellement le résultat ; rejeter les silhouettes artificielles, halos et détourages dégradant l'esthétique. Ne pas détériorer un portrait déjà approuvé.
- Favoriser les compositions doubles ou multiples en 16:9 lorsque la narration les justifie, avec équilibre, lisibilité, sources distinctes et sans association historique trompeuse. Préserver les éléments utiles et les proportions. Conserver la patine des journaux et documents originaux ; ne pas fabriquer de fac-similé.
- Vérifier les sources, droits, identité et attribution des images avant publication. Un visuel provisoire ou une restauration non validée n'est pas un média final.

### 6.2 — Sous-titres FR/EN : contrôle bloquant
- Afficher la phrase complète au début de son énonciation, jusqu'au sous-titre suivant selon le calage réel ; pas d'accumulation ni répétition progressive.
- Deux lignes maximum, équilibrées, avec des coupures grammaticales naturelles. Aucun mot orphelin sur une deuxième ligne. Ne pas réduire arbitrairement la police pour faire entrer le texte ; mesurer la largeur réelle des glyphes dans la zone utile et redistribuer les lignes. Un sous-titre intrinsèquement composé d'un seul mot sur une seule ligne n'est pas un orphelin.
- Vérifier la marge, la hauteur réelle des deux lignes, l'absence de débordement, la ponctuation, l'orthographe, la correspondance exacte avec la narration audible et la synchronisation. Si la phrase ne peut tenir correctement, signaler pour correction éditoriale et resynchronisation validées.
- Appliquer la même norme aux cinq récits de Paris 05 et à toutes les versions FR/EN ; les coupures linguistiques peuvent différer, mais le style doit rester identique.

### 6.3 — Narration, musique et conception sonore
- Musique adaptée dans chaque STOP, audible et cohérente avec le récit ; transitions progressives, pas de coupures ou redémarrages arbitraires. Préserver les silences artistiques justifiés. Sources musicales et droits documentés (Pixabay : titre, auteur, URL, date, certificat et vérification Content ID).
- Pistes séparées : voix, musique, ambiances, effets et son historique. Priorité à l'intelligibilité de chaque phrase ; aucun effet ne doit masquer une information importante. Si nécessaire, ajuster le placement temporel ou le niveau puis vérifier à l'écoute. Contrôler saturation, niveaux relatifs, continuité et acoustique cohérente avec le lieu. Identifier les reconstitutions sonores comme telles.
- Préserver le son historique des documentaires et ne pas superposer une narration Velvet Passport au commentaire historique (cf. §1). Toute orchestration ajoutée est une piste indépendante, explicitement validée, sans effacement du son original.
- Contrôler la prononciation des noms, sigles et termes historiques et la fidélité au texte approuvé.

### 6.4 — Barrières de validation et preuve
1. Avant assemblage : contrôler les sources, droits, restauration, cadrage, compositions, textes et pistes audio.
2. Avant export : contrôler systématiquement chaque cue (largeur, deux lignes maximum, aucun orphelin, timing, marge), les dimensions vidéo, la durée image/son, le décodage, l'absence de saturation et la présence des preuves de validation. Refuser le statut FINAL en cas d'échec ou de preuve manquante.
3. Après rendu : visionnage plan par plan puis lecture continue du STOP avec écoute réelle, et contrôle sur téléphone. Vérification humaine de l'esthétique, de la lisibilité, de la prononciation, de l'intelligibilité, des transitions, de la fidélité historique et de la cohérence des compositions. Les métriques numériques ne remplacent pas cette validation.
4. Après assemblage du parcours : harmonisation inter-STOP de l'introduction à la conclusion ; comparaison FR/EN. Aucun PASS_LOCK global sans contrôle complet. Conserver les validations antérieures ; ne retoucher que les anomalies identifiées, avec contrôle de non-régression.
5. Inscrire chaque anomalie découverte dans le registre des défauts, avec STOP, timecode, langue, preuve, correction, résultat du nouveau test et règle réutilisable. Automatiser les contrôles mesurables et maintenir un contrôle humain pour les critères artistiques. Ne jamais déclarer un contrôle automatique opérationnel avant implémentation et test réels.

### 6.5 — Application immédiate à Paris 05
- Contrôle d'harmonisation obligatoire : Appert, Sebaï–Curiel, Joséphine, Libération de Paris, Beaufort–Nemours, ainsi que l'introduction, les transitions et la conclusion.
- Terminer les corrections ciblées de Sebaï : intelligibilité de la phrase masquée par un effet, mise en page du journal, prononciation du sigle FLN, cohérence entre narration et visuels documentaires, redistribution des sous-titres déséquilibrés.
- Recontrôler Appert et Joséphine avec le même gabarit avant assemblage final FR ; contrôler également les deux autres récits. Ne pas rouvrir les choix approuvés sans défaut constaté.
- Finaliser et harmoniser Paris 05 FR avant de produire les versions EN définitives ; contrôler les deux langues avant validation finale du parcours.
- Le passage à la cadence industrielle est conditionné par la validation de ce banc d'essai et des barrières réutilisables. La qualité prime sur la cadence.

**Règle anti-récidive : un défaut identifié dans Paris 05 ne doit pas être reproduit dans les autres parcours.** Cette section est la référence normative commune ; elle n'est ni un rapport de tests exécutés ni une certification des vidéos existantes.


---

## 7. Editorial Identity Protocol™ — LOCK du 9 décembre 2026

**Décision de la direction : chaque STOP adopte une posture d'écriture documentaire spécialisée avant toute rédaction.** Règle universelle obligatoire pour les 66 parcours, toutes destinations, en français et en anglais. Le gabarit technique et les exigences des sections 1–6 demeurent intacts. La personnalité éditoriale varie selon le sujet ; l'identité visuelle et les normes techniques Velvet Passport restent communes.

### 7.1 — Choix de la posture dominante

| Genre | Posture du rédacteur | Construction narrative |
|---|---|---|
| Policier et judiciaire | Journaliste d'investigation | Faits, indices, pièces du dossier, témoignages, contradictions, révélations successives, questions ouvertes. |
| Guerre | Correspondant de guerre et historien | Contexte militaire, enjeux, événements documentés, conséquences humaines et historiques. |
| Biographique | Biographe | Personnalité, parcours, motivations documentées, relations, décisions, ruptures et héritage. |
| Historique | Historien et journaliste historique | Contexte, chronologie, causes, rapports de force, conséquences et portée des événements. |
| Artistique | Historien de l'art | Œuvres, création, techniques, influences, contexte et signification. |
| Architectural et patrimonial | Spécialiste du patrimoine | Observation du lieu, construction, transformations, détails et usages. |
| Scientifique | Journaliste scientifique | Question, découverte, méthode, preuves, résultats, limites et enjeux. |
| Politique | Journaliste politique | Institutions, décisions, rapports de force, acteurs et conséquences documentées. |

Liste extensible selon les sujets. Les genres peuvent être combinés ; désigner une posture dominante et, si utile, une posture secondaire, avec justification.

### 7.2 — Fiche d'identité éditoriale obligatoire par STOP

Avant écriture : consigner dans le MASTER éditorial du parcours le genre dominant et secondaire, la posture du rédacteur, l'angle, la question centrale, le vocabulaire spécialisé, la progression des informations, le rythme et la tension, les sources et preuves, le lien au lieu visité, l'identité musicale, les ambiances et effets, la logique visuelle, les critères de validation FR/EN et la version du texte. Chaque séquence doit contribuer à l'angle retenu. L'écriture doit être conçue pour être entendue, pas seulement lue.

### 7.3 — Exigences rédactionnelles

- Précision et densité informative : noms, dates, lieux, fonctions et circonstances documentées quand elles éclairent le sujet ; bannir banalités, répétitions, transitions creuses, formulations pseudo-juridiques (« nous ne devons pas », « nous ne pouvons pas ») et suspense artificiel de série B. Éviter les affirmations sensationnalistes ou non sourcées.
- Faire progresser la curiosité du spectateur par la découverte des faits, la construction narrative et des questions pertinentes ; ne pas inventer de dialogues, pensées, motivations, scènes, preuves ou certitudes. Attribuer sobrement les témoignages et accusations à leurs sources et intégrer naturellement les incertitudes importantes. Respecter les victimes et les personnes citées.
- Chaque visuel doit informer, situer ou éclairer la narration. Aucun remplissage. Les reconstitutions typographiques doivent porter une mention lisible indiquant leur nature, avec source et date, sans se faire passer pour un fac-similé original. Ne pas inventer les éléments de publication.
- Concevoir la bande sonore en fonction du genre et de chaque séquence : courbe de tension, musique adaptée, effets et ambiances motivés par le récit, pauses utiles, transitions progressives. Dans Sebaï, accompagner les explosions documentées par des effets sonores identifiés comme reconstitutions, distincts de la voix, avec acoustique cohérente ; intensifier la musique selon la progression, sans masquer la narration. Respecter §6.3 et préserver les sons d'archives.

### 7.4 — Application immédiate : Paris 05

| STOP | Posture dominante et complémentaire |
|---|---|
| Ernest Appert | Historique et photographique |
| Laïd Sebaï–Henri Curiel | Investigation policière et judiciaire |
| Joséphine de Beauharnais | Biographique et artistique |
| Libération de Paris | Correspondant de guerre et historien |
| Beaufort–Nemours | Investigation historique et biographique |

Sebaï : la révision éditoriale V5 est à poursuivre avant verrouillage définitif de la nouvelle narration ; conserver les séquences, sources et décisions déjà approuvées sauf corrections éditoriales explicitement nécessaires et approuvées. Contrôler l'intégration sonore, les sous-titres et les raccords après toute modification.

### 7.5 — Barrière éditoriale et anti-récidive

Avant le LOCK ÉDITORIAL (§2) : présence et validation de la fiche d'identité, contrôle du texte intégral selon sa posture, lecture à voix haute, vérification factuelle et des attributions, cohérence texte–image–son. Refuser le verrouillage éditorial si la posture est absente, si des passages restent génériques ou si des affirmations essentielles ne sont pas étayées. Vérifier la version anglaise avec la même exigence de genre et de fidélité, sans traduction mécanique du rythme français. Après rendu : contrôle humain de la qualité narrative et de la conception sonore, conformément aux barrières §6.4.

**Statut : norme éditoriale approuvée, obligatoire immédiatement.** La mise en œuvre dans les manifestes et les contrôles logiciels reste à effectuer et à tester ; l'inscription au MASTER ne constitue ni une certification des STOP existants ni une preuve d'automatisation.
