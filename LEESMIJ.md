# Laatste code — Yvonta Body Factory / avatar creator

Start: README.md (installatie + API), CHANGELOG.md (alle passes,
exacte reproduceer-commando's, wat getest/afgekeurd is).

## Wearables wisselen in je app
Elke wearable is een aparte GLB met hetzelfde 31-joint skelet:
- GET /v1/wearables                                  (catalogus)
- GET /v1/avatar/{id}/hair/{hair_name}               (bijv. ponytail01, short01)
- GET /v1/avatar/{id}/clothing/{clothes_name}        (bijv. male_casualsuit01)
- GET /v1/avatar/{id}/shoes/{shoes_name}             (bijv. toigo_ankle_boots_male, shoes01)
- GET /v1/avatar/{id}/glasses/{style}                (rectangular_black/brown/red,
                                                      round_black, round_tortoise,
                                                      sunglasses_black)
Eerste aanvraag per avatar+item draait Blender, daarna cache.
Avatar eenmaal laden, daarna alleen de wearable-GLB vervangen.

Generator direct (zonder server): generator_core.py met
--hair-fit / --clothing-fit / --shoes-fit / --glasses-fit.

Docker: `docker build -t yvonta-body-factory .` werkt nu ook schoon
(zonder mpfb-assets/ in de map): de Dockerfile downloadt de
MakeHuman-asset-packs zelf bij het bouwen naar /opt/mpfb-assets
(system + shirts01/dress01/pants01/shoes01 + visemes/faceunits,
samen ~460 MB download, dus eerste build duurt even; daarna cache).
MediaPipe-libs (libegl1/libgles2) zitten er ook in.

Bekende grenzen: neusonderkant zonder echte holtes (geschilderde
spleten + putten), haar/baard textuur- of kaartgeometrie.
