"""Words that name no person, folded: of trades and institutions, and ordinary ones in titles.

Beside a first name a trade word leaves the name without a surname ("Salon Anna"). A missing word
only masks more names, so neither list needs completeness.
"""

# Also rare first names or a case of one. In a title they are none unless written like one. Not in
# TRADE_WORDS, which hold for parties too: there they would unmask a party such as "Stan Testowy".
ORDINARY_WORDS = frozenset(
    "buraka feng gali inne inny lady lan lesie lewa ligi marca mariny min nir normy pole ram ran"
    " raz sali stan tony van".split()
)

TRADE_WORDS = frozenset("""\
abc administracji administracyjny advisory adwokacka adwokat agencja agro air akademia akademii
akcyjna aktywnosci alfa ambi apteka aqua architekci architekt architektoniczne architektura arena
arka arkadia armii auto autobusy autokarowe automatyki automotive autostrad badawcza badawczo
badawczy bajka baltic bar bau baza best bez bezdomnych biale bialej bialymstoku biblioteka bielsko
bielsku bio biskupi biuro biurowy biznes biznesu blacharstwo blue bohaterow boleslawcu browar bruk
brukarskie brukarstwo bud budowa budowlana budowlane budowlano budowlany budowlanych budownictwa
budownictwo budowy budynkow building business bydgoszcz bydgoszczy bydlo bytom bytomiu capital
care cargo cars catering center centrala centralny centrum chelmie chem chlopska chorob chorych
chorzowie chrzanowie ciastkarnia ciechanowie cieplnej cieszynie ciezarowe city clean cleaning
clinic com company complex concept construction consult consulting control cukiernia czarna czarne
czerwony czesc czestochowie czyszczenie dabrowie dachy data debicy dekarskie dekarstwo dekoracje
delta dentystyczny departament design development digital dla dolna dolne dolnoslaski dolnoslaskie
dolny dom doradztwa doskonalenia dostawa doswiadczalny drog drogowa drogowe drogowego drogowo
drogowy drogowych druk drukarnia duo duza duze duzy dwor dyrekcja dystrybucja dzialania dzieci
dzieciom dziecka dzielnica dzielnicowe dzielnicy eco edu edukacja edukacji edukacyjne edukacyjno
efekt ekipa eko ekonomiczno ekonomicznych ekspert elblagu electric elektro elektroinstalacje
elektrownia elektryczne elektrycznych elektryk else energetyczna energetyka energetyki energia
energii energo energy engineering epidemiologiczna ergo eskulap euro europa europe europejskie
events expert export fabryka factory fhu finansow firma firmy fitness florystyka food foods forest
foto fotografia fphu fryzjer fryzjerski fryzjerskie fund fundacja fundusz funduszu future gabinet
gabinety games garaz garden garmazeria gastro gaz gdansk gdanskim gdansku gdyni gdynia generalna
geo geodeta geodezyjne glass gliwicach global gmbh gmin gmina gminie gminna gminne gminny gminy
gnieznie gor gora gorlicach gorne gornicza gorniczej gorze gorzowie gospoda gospodarczego
gospodarczy gospodarka gospodarki gospodarowania gospodarstwo grafika granicznej grodzisku grojcu
group grupa handel handlowa handlowe handlowo handlowy handlu health healthcare hodowla holding
home hospicjum hotel hotele house hub hurt hurtownia hydrauliczne hydraulik hydro idea ii iii
imienia imieniu import inc industry info informatyczne infrastruktura infrastruktury inicjatyw
inicjatywa innovation innovations innowacji inspektor inspektorat instal instalacje instalacyjne
instalator instalatorstwo instruments instytut integracji integracyjnymi inter international
introligatornia invest investment investments inwalidow inwest inwestycje inwestycji inzynieria
inzynierii inzynieryjno inzynieryjnych izba jadlodajnia jarocinie jaroslawiu jasle jaworznie
jeleniej jest jezykowa jezykowe kaliszu kamieniarski kamieniarstwo kanalizacja kanalizacji
kancelaria karny katowicach katowice kawiarnia kielcach kielce klaster klima kliniczny klinika
klodzku klub klubik kolo kolobrzegu kominiarski komisji komunalna komunalne komunalnej komunalny
komunalnych komunikacja komunikacji komunikacyjne koninie kopalnia koparka koparki kosmetyczny
kosmetyka koszalinie kraina krajowej krajowy krajowych krakow krakowie krawiectwo krolowej krosnie
kruszywa krwiodawstwa krwiolecznictwa ksiegarnia ksiegowe ksiegowosc ksztalcenia kujawsko kultury
kursy kwiaciarnia kwiaty lab laboratorium labs lakiernictwo lasow lasy leczenia lecznictwa
leczniczy legnicy lek lekarska lekarski lekarz lesne lesnych liceum lift light line llc lodz lodzi
lodzkie lodzkiego logistic logistics logistyka logopedyczny lokal lokalna lokalnej lokatorsko
lomzy lotnictwa lowiczu ltd lub lubelskie lubelskim lubinie lublin lublinie lubuskie lux mala
malarskie malarstwo male malopolska malopolski malopolskie malowanie maluch malucha maly man
management marine market masaz master maszyn maszyny mazowieckie mazowieckim mazurskie mazury
meble mebli mechaniczne mechaniczny mechanika med medi media medica medical medycyna medycyny
medyczna medyczne medycznego medycznej medyczny medycznych mega metal miasta miasto miejska
miejski miejskich miejskie miejskiej miejsko mielcu mienia miesne mieszkaniowa mieszkaniowej
mikolowie ministerstwa ministerstwo mistrzostwa mleczarska mlodziezowy mlodziezy mobile
modernizacji montaz montazowe mostow mostowe mostowych moto motors mswia multi muzeum myjnia
myslenicach nad nadlesnictwo nadzory naprawa naprawy narodowe narodowego narodowej narodowy nasza
nasze nauczycieli nauk nauka nauki naukowo net nie niepelnosprawnych niepelnosprawnym niepubliczna
niepubliczne niepubliczny nieruchomosc nieruchomosci nieruchomosciami nil non nova nowa nowe nowej
nowy nowym nzoz obsluga obslugi obuwie ochotniczych ochrona ochrony oczyszczania oddzial
oddzialami odpadami odpadow odpowiedzialnoscia odziez office ogolnoksztalcacych ograniczona
ogrodnicze ogrody oil okna okregowa okregowy olimpijczykow olsztyn olsztynie omega one onkologii
opakowania open operator opieki opiekunczo opole opolskie opolu opony optyk oraz organizacji osob
osobowe osobowy osrodek ostrodzie ostrolece ostrowcu oswiatowych oswiaty oswiecimiu otwartego
owoce paliwa panstwa panstwowe panstwowej panstwowy panstwowych parafia parafii partner partners
pensjonat per perfect perfekt pgl pharma phu piekarach piekarnia pielegnacja pielegniarska pile
piotrkowie pizzeria pks placowek plast plastics plocku pluc plus pod podkarpacki podkarpackie
podlaskiej podlaskim podrozy podstawowa podstawowej pogotowia pogotowie pogrzebowe pogrzebowy
point poland policji poligrafia politechnika polityki polnoc polonia polskich polskie polskiego
polskiej poludnie pomoc pomocy pomorskie pomorze pompy ponadpodstawowych port power powiat
powiatowa powiatowe powiatowy powiatowych powiatu pozarnej poznaniu pph pphu ppuh pracownia pracy
praktyka pralnia prawna prawny premium press prezero prima prime print pro producent producentow
production produkcja produkcji produkcyjna produkcyjne produkcyjno produkcyjny profit progress
project projekt projektow projektowa projektowanie projektowo projekty prokuratura promocji prosta
prywatna prywatne prywatny przedsiebiorczosci przedsiebiorstwem przedsiebiorstwo przedszkole
przedszkoli przedszkolne przedszkolny przemyslu przetworstwa przewoz przewozy przy przychodnia
przyjaciol przystan przyszlosc psychiatryczny psychologiczny publiczna publiczne publicznego
publiczny publicznych puh punkt raciborzu rada radca radcy radio radomiu rail raj ratunkowego
razem recycling recykling recyklingu red regionalna regionalne regionalnego regionalny
rehabilitacji rehabilitacyjny rejonowy reklama reklamy rekreacji remont remontowo remonty research
restauracja restrukturyzacji robot robotics roboty rodzin rodzinie rodziny rol rolne rolnictwa
rolniczego rolniczych rolnik rolny ropczycach roslin rozwoj rozwoju ruchu rudzie rybackie rybniku
rzecz rzeczoznawca rzemieslnicza rzemioslo rzeszow rzeszowie rzymskokatolicka rzymskokatolickiej
saczu sad salon sam sami samochodowe samochodowej samochodowy samochody samodzielny samopomoc
samorzadowe samorzadowy san sanatorium sanitarne sanitarno santa science security service services
serwis siec sieci siedlcach siedziba sieradzu sila silesia skarb skarbowej sklep slaskich slaskie
slaskiego slaskiej slaskim slawa slonecznej slupsku slusarstwo smart socjalna socjalny soft
software sol solar solution solutions sosnowcu spa specjalistyczna specjalistyczne specjalistyczny
specjalistycznych specjalny specjalnych spedycja spoldzielczy spoldzielnia spoleczna spoleczne
spolecznego spolecznej spoleczno spolecznych spolka sport sportowe sportowego sportowy sportu
spozywczej spraw sprzatanie sprzedaz sprzetu spzoz sro srodmiescie srodowiska stacja star stara
stare starostwo stary starym steel stolarnia stolarstwo stoleczne stomatologia stomatologiczna
stomatologiczny stomatologii stosowanych stowarzyszenie strazy strefa studia studio support
suwalkach swiadczenie swidnicy swietokrzyskie swietokrzyskim system systems systemy szczecin
szczecinie szkol szkola szkolen szkolenia szkolenie szkolno szkoly szpital sztucznych sztuki targu
tarnowa tarnowie tartak taxi team teatr tec tech techniczne techniczno technicznych technik
technika techniki technologiczny technologie technologies technologii technology terapeutyczny
terapia terapii tlumacz tlumaczenia tomaszowie tools top toruniu tour towarowy towarzystwo trade
trading training trans transport transportowa transportowe transportowo transportowy transportu
travel truck turystyczny turystyka turystyki tynki ubezpieczen ubezpieczenia uni uniwersytecki
uniwersytet uniwersytetu uroda urody urzad urzadzen uslug usluga uslugi uslugowa uslugowe uslugowo
uslugowy ustawicznego utrzymania uzdrowisko uzdrowiskowe vision vita walbrzychu warminsko
warszawie warszawy warsztat warzywa wdrozeniowe wesele wesola wesole weterynarii weterynaryjna
weterynaryjne weterynaryjny wewnetrznych wiejska wiejski wiejskie wieliczce wielka wielkie
wielkiej wielkopolska wielkopolski wielkopolskie wielkopolskim wielobranzowe wielospecjalistyczny
wlasnosciowa wlkp wloclawku wod wodne wodnej wodno wodociagi wodociagow wody wojewodzkich
wojewodztwa wojewodztwo wojskowy wola woli work world wroclaw wroclawiu wroclawskie wschod wsi
wsparcia wspierania wspolnicy wspolnych wychowania wychowawczy wychowawczych wydawnictwo
wykonawstwo wykonczenia wykonczeniowe wynajem wyposazenie wypozyczalnia wyroby wytwornia zachod
zagospodarowania zakatek zaklad zakladow zaklady zamek zamosciu zaopatrzenie zarys zarzad
zarzadzania zawodowego zawodowej zawodowych zdjecia zdroj zdroju zdrowia zdrowie zdrowotnej
zegarmistrz zerowka zespol zespolony zielen zieleni zielone zielonej zielony ziemi ziemne zlobek
zlobkow zlom zoz zwierzat zwierzeta zycia zywnosc
""".split())
