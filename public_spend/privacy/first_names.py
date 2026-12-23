"""Nearly all first names borne by 50 or more living persons in the PESEL register, no counts.

Source: "Lista imion występujących w rejestrze PESEL" of the Ministry of Digital Affairs, first
names as of 2026-01-20 (https://dane.gov.pl/pl/dataset/1667), licence CC0 1.0. Names are folded,
each is listed under the sex that bears it more often, and words of trade names are left out.
"""

FEMALE = frozenset("""\
aaliyah abigail ada adamina adel adela adelaida adelajda adele adelheid adelia adeliia adelina
adeline adi adina adolfa adolfina adriana adrianna aelita afina afrodyta agam agata agatha agathe
agnes agnese agnieszka agustina ahata ahlaia ahnesa ahniia aicha aida aidana aigerim aigul
aikaterini aileen ailin aimee aina ainur ainura aisel aisha aisza aizhan aksana ala alana alba
alberta albertyna albina aldona alejandra aleksa aleksandra alena alesia alessandra alessia alesya
alevtina alevtyna alexa alexandra alexia aleyna alfreda alia aliaksandra alice alicia alicja alida
aliesia aliia alina aline aliona alisa alisha alisia alisiia alison alissa aliviya aliya aliyah
aliza alla allison alma almira alodia alojza alojzja alona alvina alwina alya alyona alyssa amaia
amalia amaliia amanda amaya amber amel ameli amelia amelie ameliia ameliya amieliia amina aminat
amira amy amélia amélie ana anabel anabella anabelle anahit anais anait anamaria anastasia
anastasiia anastasija anastasiya anastassiya anastazia anastazja anat anatola anatolia anaya anda
andrea andreea andriana andrianna andriiana andrzelika andrzelina andzela andzelika andzelina anel
anelia aneliia aneta anetta anette anfisa angela angelica angelika angelina angelique angie
angielika anhelina ani ania aniceta anida aniela anika anisa anisiia anita aniuta anja anjali
anjela anka ankita ann anna annabel annabell annabella annabelle annamaria anne anneliese
annemarie anneta annette annie annika antanina antonella antonia antonina anu anush anya anzela
anzelika anzelma anzhalika anzhela anzhelika anzhelina apollinariia apolonia april arabella areta
aria ariadna ariana ariane arianna ariela ariella arina arlena arlene arleta arletta armina armine
arnika arpine aruzhan arya aryna arzu asel asenata asha ashley asia asiia asli asma assel assem
asta astrid astryda asya atena athena athina audrey augusta augustyna aura aurela aurelia aurica
aurika aurora ava avigail avital avrora aya ayala ayelet ayesha ayla aylin aynur aysel ayshat ayşe
ayşegül aza aziza azra bahar balbina barbara barbare barbora basia bazhena beata beate beatrice
beatriz beatrycze bela belinda bella benedykta benigna benita berenika bernadeta bernadetta
bernadette bernadyna bernarda bernardeta bernardetta bernardyna berta betina bettina betty betül
beyza bianca bianka bibiana bibianna birgit biruta blanca blandyna blanka bogda bogdana bogdanna
bogna bogumila boguslawa bohdana bohdanna boleslawa bozena bozenna bozhena brenda brigida brigitte
bronislava bronislawa bruna brunhilda brygida burcu buse bárbara büşra caitlin camila camilla
camille candela cansu carina carla carmel carmela carmen carol carola carolin carolina caroline
carolyn cassandra cataleya catalina catarina caterina catherine cecilia cecylia celestyna celia
celina celine ceren chaja chana chanel chantal chantelle charlotta charlotte chelsea chen chiara
chloe chloé christa christiana christiane christina christine chrystyna cindy claire clara
clarissa claudia colette constance corina corinna corinne cornelia cristina cynthia cyntia cyryla
czeslawa céline cătălina dabrowka dafna dafne dagmar dagmara dagna dagny daiana daisy daiva dajana
dali dalia dalida dalila damaris damiana daminika damira damla dana daneliia daniela daniella
danielle danna danuta danyila daphne daria dariana dariia darina dariya darja daromila darya
daryna dasha dayana debora deborah defne delfina delia delphine denisa denise derya diana diane
dianna dilara dilnaz dina dinara dioniza ditta divya dobrawa dobrochna dobromila dobromira
dobroslawa doina dolores domicela dominica dominika donata donna dora dorina doris dorit dorota
dorothea dorothy duygu dzesika dziana dzina dziyana dzvenyslava débora ebru ecaterina ece ecem eda
edelgarda edeltraud edeltrauda edeltraut eden edita edith edmunda edna edwarda edwina edyta efrat
eileen einat eka ekaterina ekaterine ela elaine eleanor eleanora elen elena elene eleni eleonora
elfryda elia eliana eliane elidia elif eligia elin elina elisa elisabeta elisabeth elisabetta
elise eliso eliza elizabet elizabeta elizabeth elizaveta elke ella ellen elli ellie ellina elmira
elnara elodie elsa elvina elvira elwira elyzaveta elza elzbieta ema emanuela emi emila emili
emilia emiliana emilie emiliia emilija emiliya emilly emily emine emma erica erika erin erna
ernesta ernestyna erwina eryka esma esmeralda esmira esra estefania estela estella estelle ester
estera esther eszter eteri eudokia eufemia eufrozyna eugenia eulalia eunice eunika euzebia eva
evangelina evangeline eve evelin evelina eveline evelyn evgenia evgeniia evgeniya evghenia
evialina ewa ewelina eylül ezgi fabiana fabienne fabiola faina faith fanny farah farida fariza
fatemeh fatima fatma faustyna federica felicia felicja felicyta feliksa fernanda fidan filipina
filomena fiona flavia flawia flora florence florencia florencja florentina florentyna floriana
florianna fortunata frances francesca francisca franciszka franziska freya frida frieda fryda
fryderyka gabriela gabriella gabrielle gabryela gaia gaja gali galia galina galit galya galyna
gamze ganna gaya gayane gemma genevieve genowefa georgia georgina geraldine gerarda gerda gertruda
gili gina giorgia giovanna gisela giselle gita giulia giuliana gizela gizella gizem gladys gloria
gohar grace graciela gracja gracjana grazyna greta gryzelda gudrun gulmira gulnar gulnara gulnaz
gunay gunel gustawa gvantsa gözde hadar hadas hagar hagit haiane hailey halina halszka halyna hana
hania hanka hanna hannah hannelore hasmik hatice hava haya hazel heather hedwig heidi helen helena
helene helga henrieta henrietta henryka hermenegilda hermina heronima herta hiacenta hiacynta
hieronima hila hilaria hilda hildegard hildegarda hlafira hloriia holly hong honorata hortensja
hrazhyna hristina hulnara huong hélène iamze iana ianina iaroslava iasmina ida idalia ielyzaveta
ieva ievgeniia iga ignacja iia ilana ilaria ilariia ildiko iliana illona ilona ilse ilza iman
imelda ina inbal inbar india indira ines inesa iness inessa inez ineza inga inge ingeborg
ingeborga ingrid ingrida ingryda inha inka inna inès inés inês ioana ioanna iolanta ionela ira
irada iraida irem irena irene irina irine iris irit irma irmgard irmgarda irmina iryna isabel
isabela isabell isabella isabelle isla ismena ita iulia iuliana iuliia iva ivana ivanka ivanna
iveta ivetta ivona ivonne ivy iwa iwanna iweta iwetta iwona iwonka iwonna iza izabel izabela
izabella izaura izolda izydora jacqueline jade jadwiga jagienka jagna jagoda jamila jana jane
janet janeta janetta janette janice janina janine janka janna jaqueline jarmila jaroslava
jaroslawa jasmin jasmina jasmine jazmin jeanette jeanne jeannette jekaterina jekatierina jelena
jenifer jennifer jenny jesica jesika jessica jessika jing joan joana joanna joanne johana johanna
jola jolanta jolenta jolita josefina josephine jovana jowita joy joyce jozefa jozefina juana judit
judith judyta julia juliana julianna julie juliet julieta julietta juliette juliia julija julita
julitta justina justine justyna juta jutta jyoti júlia kaia kaja kalina kalyna kama kamala kamelia
kamila kamilia kamilla karalina karen karena karima karin karina karine kariona karla karmela
karmen karola karolina karoline karyna kasandra kasia kasjana kassandra kataleja katalin katalina
katarina katarzyna katarína kate katerina kateryna kateřina katharina katherine kathleen kathrin
kathryn kathy katia katie katja katrin katrina katsiaryna katya kaya kayah kayla kazimiera kelly
kenza keren kerstin kesja ketevan ketevani khadija khadizhat khalida khatia khatuna khava kheda
khristina khrystsina khrystyna kiara kim kimberley kimberly kinga kira klara klarysa klaudia
klaudyna klavdiia klementyna kleopatra klotylda klára koleta konrada konstancja konstantina
konstantyna konul kora koralia kordula korina kornela kornelia koryna kristin kristina kristine
krisztina kryspina krystiana krystina krystsina krystyna krzysztofa ksawera ksenia kseniia kseniya
ksymena kunegunda kvitoslava kwiryna kylie kyra kübra lada laetitia laila lala lali lalita laman
lamia lan lana lara larisa larissa larysa latika laura lauren laurencja lavinia lawinia laxmi
layla lea leah lechoslawa leia leidy leila lejla lela lena lenka leokadia leona leonarda leonia
leonida leonie leonila leonora leontyna leopolda lesia leslawa lesya leticia letizia letycja leyla
lia liana lianna liat libi lida lidia lidiia lidiya lidziya liena ligia lihi liia lija lika lila
lilach lili lilia liliana liliane lilianna liliia lilija lilit lilith liliya lilja lilla lilli
lillia lillian lilliana lilly lily lilyana limor lin lina linda linh liron lisa liuba liubava
liubomyra liubou liubov liubovi liubow liudmila liudmyla liusia liv livia liwia liya liza lizaveta
lizeth lizi lola lolita longina lora loredana lorena loreta loretta lorraine lotta louisa louise
lourdes luana luba lubomila lubomira lubov lubow lucia luciana lucie lucila lucja lucjana lucjanna
lucy lucyna lucía ludgarda ludmila ludmyla ludomila ludomira ludoslawa ludwika ludwina luisa luiza
lukrecja luna lusine luz lydia lyubomyra lyubov lyudmila lyudmyla léa léna maayan madeleine
madeline madina madison madlen madlena madona magali magda magdalena magdalene maggie mahdalyna
mai maia maiia maira maja majka maka makka maksymiliana malak malena malgorzata malika malina
malka malvina malwina manana manisha manon manuela mara marcela marcelina marcella marcia
marcjanna margaret margareta margarete margarethe margaretta margarita margaryta margerita
margherita margit margita margo margot margota marharita marharyta mari maria mariam mariami
mariana marianna marianne maribel marica maricel marichka marie mariela mariem marieta marietta
mariia marija marika marilyn marina mariola marion mariona marisa marisol marissa marita mariya
markha markéta marlena marlene marta martha martika martina martine martyna marwa mary marya
maryam maryana maryia maryla maryna marysia marzanna marzena marzenna marzolena maría masha masza
mathilda mathilde matilda matilde matylda maura may maya mayra mayya medina megan megi mei mela
melana melani melania melanie melaniia melaniya melek melike melina melinda melisa melissa melita
melody merav mercedes mercy meri meriem meruyert merve meryem mia micaela michaela michalina
michela michelle mieczyslawa mihaela miia mija mika mikaela mila milada milagros milana milaniia
milena milenia milica miliena milka milla millie miloslawa mina mira mirabella miranda miraslava
mirela mirella miriam mirona miroslava miroslawa mirra mirta mishel miya modesta molly mona monica
monika monique mor moran mya mykhailyna mylana myriam myroslava myroslawa mzia mária mélanie
mădălina naama nada nadejda nadezda nadezhda nadia nadiezda nadiia nadija nadin nadina nadine
nadiya nadja nadya nadzeya nadzieja naila naira nana nancy nani naomi narcyza nargiz nargiza narin
narine narmin nastasiia nastassia nastazja nastia natacha natali natalia natalie nataliia natalija
nataliya natalja natalka natallia nataly natalya natascha natasha natasza natela nathalia nathalie
natia nato natália nawojka naya nazira nazli nefeli neha nel nela neli nelia nell nella nelli
nellia nellie nelly nelya neonila neta netta nga nia nicol nicola nicole nicoleta nicoletta
nicolette nicoll nicolle nigar nika niki nikol nikola nikole nikoleta nikoletta nikolina nila nili
nilufar nina ninel nino nisha nitzan noa noelia noelle noemi nofar noga nona nonna noor nora norma
nour noya nune nuray nuria nurit nyasha octavia odarka odeta odetta ofelia ofri oksana oktawia ola
oleksandra olena olesea olesia olesya olexandra olga olha olia olimpia olivia oliviia oliwia
olympia oresta oriana orina orit orly orna ornella oryna orysia oryslava orysya osnat otolia
otylia oxana palina paloma pamela paola paraska paraskoviia patience patricia patrizia patrycia
patrycja paula paulina pauline pavlina pavlyna pelagia penelope perla petimat petra petronela
phoebe phuong pia pikria pinar pnina pola polianna polina pooja prakseda precious priscila
priscilla priya priyanka przemyslawa qian rabia rachel rachela radmila radoslawa radzislawa
rafaela rahela raisa rajmunda ramila ramina ramona rana rania raquel raya rayana rayisa rebeca
rebecca rebeka regina rehina rena renata renate renee renislawa reut riana rima rimma rina rita
rivka riwana roberta rocio rodica rodika roksana roksolana roksoliana roma romana romaniia romanna
romi romina romualda romy rona roni ronit ronja rosa rosalia rosalie rosana rosanna rose rosemarie
rosie rosita roswita rotem rowena roxana roxanna roxanne roza rozalia rozaliia rozanna rozwita
rubina ruby rufina rumbidzai rusalina ruslana rusudan rut ruta ruth ruzana ruzanna ryma rymma
ryszarda ryta sabina sabine sabrina safia safiya saida sally salma salome salomea saltanat salwina
samanta samantha samia samira samuela sana sandra sandrine sandy sangita santana sapir sara sarah
sarit sarita sarra sasha saskia saturnina savannah sawa scarlett scholastyka seda selen selena
selin selina selma sema sena serafima serafina serafyma serena sevda sevil sevinj seweryna shaked
shani shanti sharon sheila shelly shir shira shiri shirin shirley shirly shlomit shorena shoshana
sibel sienna sigal sigrid silvana silvia silviia silvina silviya sima simona sita siuzanna sivan
skye slawomira sneha snejana snezhana sniazhana snizhana snizhanna sofi sofia sofie sofiia sofija
sofiya sofya sofía solange solomia solomiia solomija solomiya sona sonia sonja sonya sophia sophie
sopiko sopio soraya stafaniya stanislava stanislawa stefania stefanie stefaniia stefaniya stela
stella stepaniia stepaniya stephanie stéphanie sude sulamita summer sunita susan susana susanna
susanne suzan suzana suzanna suzanne svetlana sviatlana sviatoslava svietlana svitlana swietlana
swietoslawa switlana sybila sybilla sydney sydonia sylvia sylvie sylwana sylwestra sylwia sylwina
syntia syuzanna szarlota tacjana tadeusza taia taida taisa taisia taisiia taisiya tali talia tamar
tamara tamari tamila tamta tamuna tania tanja tanya tanzila tara tarana tarsylia tatevik tatia
tatiana tatjana tatsiana tatyana tea teia tekla telimena teodora teodozja teofila teona teresa
tereza tessa tetiana tetyana thea theresa therese thi thu thuy thị tia tiana tiffany timea tina
tinatin tola tomira tonia tosia trauta tsira tulia tuğba tuğçe ula ulada uladzislava ulana uliana
ulyana uma ursula urszula ustyna valentina valentine valentyna valeria valerie valeriia valeriya
valeryia valiantsina vanda vanesa vanessa varvara vasiliki vasilina vasilisa vasylisa vasylyna
vasylysa venera vera veranika vered veronica veronika veronique vesna vicky victoria victoriia
viera vieronika vika viktoria viktoriia viktorija viktoriya viktoryia vilena vilma viola violet
violeta violetta viorica viorika vira virginia vitaliia vitalina vitaliya vittoria vivian viviana
viviane vivien vivienne viyaleta vlada vladislava vladlena vladyslava vlasta volha volodymyra
vusala waclawa walburga waldemara walentina walentyna waleria waleska waltraud waltrauda waltraut
wanda wanesa wanessa warwara wendy wenesa wera weronika wieceslawa wielislawa wienczyslawa wiera
wieslawa wiktoria wiktoriia wiktorija wilhelmina wilma wincenta wincentyna wiola wioleta wioletta
wira wirginia wislawa wita witoslawa wiwiana wladyslawa wlodzimiera wlodzislawa xenia xymena yaara
yadviha yael yana yanina yanna yara yaraslava yarden yaroslava yaroslavna yaryna yasemin yasmin
yasmina yasmine yauheniya yağmur yekaterina yekateryna yelena yeliena yelizaveta yelizavieta
yelyzaveta yesenia yeseniia yeva yevanhelina yevdokiia yevgeniia yevgeniya yevhena yevhenia
yevheniia yevheniya ying yolanda yuli yulia yuliana yulianna yuliia yuliya yulyana yuna yustyna
yuzefa yvette yvonne zahra zainab zaira zaklin zaklina zalina zamira zaneta zanetta zanna zara
zarema zarina zbigniewa zdzislawa zefiryna zehra zeinab zelma zenaida zenia zenobia zenona
zenoviia zeynep zhana zhanna zhasmin zhasmina zina zinaida zinoviia zipora zita zlata zlatoslava
zoe zoey zofia zofiia zohar zoi zoia zoja zoreslava zoriana zoryana zoryna zosia zoya zoé zoë
zsuzsanna zukhra zulfiia zuza zuzana zuzanna zygfryda zygmunta zygryda zyta zywia ágnes éva özge
özlem şeyma
""".split())

MALE = frozenset("""\
aaron abbas abbos abdalla abdallah abdel abdelkader abdellah abdelrahman abdul abdulaziz abdulla
abdullah abdullo abdulrahman abdumalik abdur abdurrahman abel abhijith abhilash abhishek abid abin
abraham abram abror abu abubakar abubakr achim adalbert adam adarsh adem adham adil adilet aditya
adnan adolf adolfo adrian adriano adrien adrián agil agus agustin agustín aharon ahmad ahmed ahmet
aibek aidan aidar aiden ajay ajith akaki akash akbar akhil akhmad akhmed akif akim akin akmal
akmaljon akram aksel akshay alaa alain alan alban albert alberto albin aldo alec aleh alejandro
alek aleko aleks aleksandar aleksander aleksandr aleksandre aleksandros aleksandrs aleksei aleksej
aleksejs aleksey aleksi aleksiej aleksy alen ales alessandro alessio alex alexander alexandr
alexandre alexandros alexandru alexei alexey alexis aleš alfons alfonso alfred alfredo algiment
ali aliaksandar aliaksandr aliaksei alibek alijon alik alika alikhan alim alin alireza alisher
allan allen almaz alois alojzy alon alp alper alperen altynbek alvaro alvin alwin amadeus amadeusz
amal aman amar ambrozy amer amil amin amine amir amiran amirani amit ammar amos amr amrit anand
anar anas anastasios anastazy anatol anatoli anatolie anatolii anatolij anatoliusz anatoliy
anatoly anders anderson andi andranik andre andreas andrei andrej andrejs andres andrew andrey
andria andrian andriej andrii andrij andris andrius andriy andro andrzej andrás andré andrés andy
aneesh angel angelo angelos anh anil anis anish ankit anoop anri antek anthony antoine anton
antoni antonii antonino antonio antonios antonius antony anvar anvarjon anwar anzelm anzor anzori
apolinary apoloniusz ara aram aras araz archie archil archili arda ardian arek aren ari arian arie
ariel arif aris ariusz ariz arjun arkadi arkadii arkadiusz arkadiy arkady arkadzi arkhyp arman
armand armando armani armen armin arnaldo arnaud arne arnel arno arnold aron arsen arseni arsenii
arsenij arseniusz arseniy arsentii arslan artak artashes artem artemii artemiusz artemiy arthur
artiom artom artsem artsemi artsiom artur arturo arturs artyom artūras artūrs arun arwid aryan
arzuman asad asadbek asaf asan asen asher ashish ashok ashot ashraf ashwin asif asilbek asim askar
askhat aslan asliddin assaf ata atakan atanas athanasios attila audrius august augustin augusto
augustyn aurel aurelian aurelio aureliusz austin avazbek avi avinash aviv avraham avram avtandil
avtandili axel ayaan ayan ayaz aydin ayhan aykhan aykut ayman aymen ayoub azad azam azamat azamjon
azar azat azer azim azimjon aziz azizbek azizjon babak bachana bachuki badri bahadir bahdan bairam
bakhodir bakhrom bakhtiyar bakhtiyor bakur baltazar balázs baptiste barak baran bariş barnaba
barry bart bartek bartlomiej bartosz baruch barys basil bastian bastien batuhan batyr bauyrzhan
bayram bazyl bazyli begench beka bekhzod bekir bekzat bekzod ben bence benedict benedikt benedykt
beniamin benjamin benny benoit benon berat berk berkay berke bernard bernardo bernd bernhard
berthold bertold bertrand besarion besik besiki beslan bharat bhim bibek bidzina bijay bijaya biju
bikash bikram bilal bilel bimal bin binod bishal bishnu bjorn björn blake blazej boaz bobir bobur
boburjon bogdan bogumil boguslaw bogusz bohdan bohuslav bojan boleslaw bondo bonifacy bora boris
borislav borys boryslav boryslaw botir bozydar bradley brahim braian brajan brandon branislav
branko brayan brendan brendon brian bronislav bronislaw bruce bruno brunon bryan burak burhan
bülent caio caleb calvin cameron camilo can caner carl carlo carlos carmelo carmine carsten casper
caspian cedric celal celestyn cem cemal cengiz cesar cezar cezariusz cezary chaim chandra chao
charles charlie chaslau chingiz chiril chirill chris christian christof christoph christophe
christopher christos chrystian cihan ciprian ciro claude claudio claudiu claus clemens clément
cody colin collin connor conor conrad constantin cornel cornelis corneliu cornelius cosmin costel
craig cristhian cristian cristiano cristin csaba cyprian cyril cyryl czarek czeslaw cédric cătălin
dachi dacjan dajan daler dalibor damazy damian damiano damien daminik damir damián damyr dan dani
daniel daniele daniiar daniiel daniil danijel danil danila danilo daniyal daniyar danny dante dany
danyil danyl danylo darek darian darii dario darius dariusz darko daroslaw darren darwin dastan
dastin dato daulet dauren dave davi david davide davit daviti davron davronbek davut davyd dawid
dawyd dean deepak dejan demetre demian demid demir demyan demyd deni denis deniss deniz dennis
denys derek detlef dev devid dexter dezyderiusz dias didier diego dieter dietmar dilan dilip
dilmurod dilshod dilshodbek dima dimitar dimitri dimitrios dinesh dinh dino dinu diogo dionisie
dionizy dipak dipendra dipesh dirk diter ditmar diyorbek dmitri dmitrii dmitrij dmitrijs dmitriy
dmitro dmitry dmytrii dmytro dobieslaw dobromil dobromir dobroslaw domenico dominic dominick
dominik dominique donald donat donatas dong doniyor doniyorbek dor dorel dorian dorin doron doston
dostonbek douglas dov dovlet dovletgeldi dovran doğan dragan dragomir dror duc dumitru dung durga
dursun dustin duvan duy dušan dvir dylan dymitr dymytrii dymytro dyonizy dzianis dzimitry dzmitry
dzmitryi dániel dávid eberhard eddy edem edgar edgardo edgars edhar edik edinson edison edmond
edmund edoardo edouard eduard eduardo eduards edvard edvin edward edwin efe efim efraim ege egemen
egon egor ehor ehud einar eitan ekrem elad elbek elchin eldaniz eldar eldor elguja elgun eli elian
elias eliasz eliezer eligiusz elijah elio eliot elisei elizbar elizeusz eljan elkhan elkin elliot
elliott elman elmar elmer elmin elmir elnur elshad elshan elton eltun elvin elvis elyor emad
emanuel emanuele emerson emil emile emilian emiliano emilio emiliusz emin emir emmanouil emmanuel
emmanuil emrah emre emzar emzari eneasz enes engelbert engin enrico enrique enver enzo eran eray
erazm ercan erdal erdem erekle eren erez erhan erhard eric erich erick erik erkan erkin erlan
ernest ernesto ernst erol ervin erwin eryk esteban ethan etibar etienne eugen eugene eugenio
eugeniu eugeniusz eustachy euzebiusz evan evangelos evgen evgeni evgenii evgenij evgeniy evgeny
evgheni evghenii ewald ewaryst eyal eyüp ezequiel eziz ezra fabian fabien fabio fabrice fabrizio
facundo fadi fahad faig faisal fakhriddin famil fares farhad farhod farid faris fariz farkhod
farrukh faruk fatih faustyn fazil fazliddin fedar federico fedir fedor felicjan feliks felipe
felix feng ferdinand ferdynand ferenc ferhat fernando filip filipe filipp filippo filippos finn
fiodar fiodor firas firat firdavs firuz flavio florian florin fouad francesco francis francisco
franciscus franciszek franck franco francois franek frank frankie franklin františek frants franz
françois fred freddy frederic frederick frederico frederik fredrik fredy friedrich fritz fryderyk
frédéric fuad fuat furkan furkat fábio félix gabil gabor gabriel gabriele gabryel gael gaetano
gaga gagik gal ganesh gang gareth garik gary gasan gaspar gaston gaurav gavin gawel gayrat gegham
gela genadi genadiusz gennadii gennadiy gennady gennaro geoffrey georg george georges georgi
georgii georgij georgios georgiy georgy gerald gerard gerardo gerd gerhard german gerrit gerson
gert gerwazy gevorg ghenadie ghennadi ghennadii gheorghe gheorghi gheorghii ghulam gia giacomo
gian giancarlo gianfranco gianluca gianni gideon giga gil gilad gilbert gilberto gilles gino
ginter giorgi giorgio giovanni giuliano giulio giuseppe givi gizo gleb glen glenn glib gniewko
gniewomir gniewosz gocha goderdzi godwin goga gogi gogita gokul gonzalo gonçalo gopal goran gordon
gotfryd govinda gracjan graham grant greg gregor gregorio gregory grigol grigoli grigor grigore
grigori grigorii grigoriy grigory gromoslaw grygorii grygoriy grzegorz guido guilherme guillaume
guillermo guram gurami gurban gurgen gurpreet gusein gustav gustavo gustaw guvanch guy gwidon
gyula györgy gábor gökhan görkem günter günther gürkan gűnter habib haci hadi hadrian hafiz hai
haim hakan hakim hakob halil hamdi hamed hamid hamlet hamza hani hans hao harald harel hari haris
harish harold harpreet harrison harry harsh hartmut harun harutyun harvey hasan hassan haydar hayk
hector heiko heinrich heinz hektor heliodor helmut henadz henadzi hendrik hennadii hennadiy
henning henri henrik henrique henry henryk henrykh heorhi heorhii herbert herman hermann hernan
hernán heronim hersz hicham hieronim hilary himanshu hipolit hiroshi hleb hlib hlieb hnat hoang
holger horacio horacy hordii horst hossam hovhannes hoàng hristo hryhorii hryhoriy hubert hugo
hugon humberto hung husein huseyin huseyn hussain hussein huy hüseyin iacob iago ian iaroslav
ibragim ibrahim ibrokhim ibrokhimjon idan ido idris idzi iegor ievgen ievgenii ifeanyi ignacio
ignacy ignat igor igors ihar ihnat ihor ikhtiyor ikrom ikromjon ilai ilan ilarion ilay ildar ilgar
ilham ilhan ilia ilian ilias ilie iliia ilija iliya ilja ilkham ilkhom ilkhomjon ilkin illa illia
illya ilya ilyas ilyos imad imam imeda imran imre indra ingo innocent intigam ioan ioann ioannis
ion ionel ionut ionuţ ioseb iosebi iosif iqbal irakli ireneusz irfan iroslaw isa isaac isac
iskandar islam islom islombek islomjon ismael ismail ismayil ismet ismoil israel issa issam istvan
istván itai itamar itan itay itzhak iulian iuri iurie iurii ivan ivane ivar ivaylo ivo iván iwan
iwo izaak izak izrael izydor jaba jacek jacenty jack jackson jacob jacobo jacobus jacopo jacques
jafar jahongir jaider jaime jairo jake jakhongir jakob jakub jalal jamal jambul james jamie jamil
jamshed jamshid jamshidbek jan janek janis janislaw jano janos januariusz january janusz jared
jarek jarema jarogniew jaromir jaroslav jaroslaw jason jasper jasur jasurbek javid javier
javlonbek javokhir jay jayden jayson jean jedrzej jeevan jeferson jefferson jeffrey jegor jeikhun
jemal jemali jens jeremi jeremiah jeremiasz jeremy jeroen jerome jerry jerzy jesper jesse jesus
jewgienij jeyhun jhoan jhon jhonatan jian jie jimmy jimsher jin jitendra jithin jiří joachim joao
joaquim joaquin joaquín jochen joe joel joey johan johann johannes john johnny jon jonah jonas
jonasz jonatan jonathan joni jonibek jordan jordi jorge jorgos jose josef joseph josh joshgun
joshua josue josé jovan jozef jozsef joão juan jude jules julian juliano julien julio julius
juliusz julián jumber jumberi jun junior jurabek juraj jurand jurek jurgen juri jurii jurij jurijs
juris justin justyn ján jános jérôme jörg jürgen jānis kaan kabir kacper kadek kadir kai kairat
kaj kajetan kakha kakhaber kakhaberi kakhramon kaleb kamal kamel kamil kamoliddin kamran kanan
kanat kanstantsin kapil karam karan karapet kareem karel karim karl karlo karol karsten karthik
kashif kasjan kasjusz kasper kaspian kay kazim kazimierz kazimir kazymyr keith kelvin kemal ken
kenan kenneth kerem kerim keshav kevin kewin kfir khachatur khagani khaled khalid khalil khamzat
khasan khayal khurshed khurshid khusan khusniddin khvicha kian kieran kilian kingsley kiran kiril
kirill kirilo kiryl klaudiusz klaus klemens klim klym klymentii koba kolin komiljon konrad
konstantin konstantine konstantinos konstanty konstantyn konstiantyn koray kordian kornel
korneliusz kosma kostas kostiantin kostiantyn kostyantyn krasimir kris krishna kristian kristof
kristofer kristoffer kristopher krisztián kryspian kryspin krystian krystyn krzesimir krzysztof
ksavier ksawery ksawier kuba kumar kunal kurt kuzma kyle kyryl kyryll kyrylo kévin ladislav lado
lajos lambert larry lars lasha laurence laurent lawrence laxman lazar leandro leanid lech
lechoslaw lee lei leif lekso lennart lennox lenny leo leon leonard leonardo leonel leonid leonidas
leontii leopold leri leslaw leszek leu lev levan levani levent levente levi levon lew lewis liam
lian liang lilian linas linus lionel lior liran liubomyr liviu liwiusz logan long longin lorenzo
lotar lothar louie louis luan lubomir luc luca lucas lucian luciano lucien lucio lucjan lucjusz
ludomir ludovic ludwig ludwik luigi luis luiz luka lukas lukasz luke lukian lukáš lutz luís
lyubomyr lászlo léo léon maciej maciek madan maddox madhu magamed magnus magomed mahammad mahdi
mahendra maher mahesh mahir mahmoud mahmud mahmut maik maikel majid majkel makar makarii makary
makhir makhmud maks maksat maksim maksimilian maksims maksym maksymilian malcolm malek malik
malkhaz malkhazi mamed mamuka mandeep manfred manikandan manish manoj mansur mansurbek mantas manu
manuchar manuchari manuel manvel maor marat marc marcel marceli marcelin marcell marcello marcelo
marcin marcjan marco marcos marcus marek marian mariano marin mario marios marius mariusz marián
mark markian markiian markiyan marko markos markus marlon marsel martin martino martsin martyn
martynian martín maruf marvin marwan maryan mason massimiliano massimo matan mate matei matej
mateo mateus mateusz matheus mathew mathias mathieu matias mats matsvei matt matteo matthew
matthias matthieu matthäus matti mattia mattias matvei matvey matviei matvii matvij matviy matwiej
matwij matías matúš maurice mauricio maurizio mauro maurycy max maxim maxime maximilian
maximiliano maximilien maximillian maximus maxwell maxym maxymilian mazlum medard mehdi mehmed
mehmet meir mekan melchior melvin menachem merab merabi merdan mert mesut metin meylis mher
michael michail michailo michal michalis michaël micheasz michel michele midhun mieczyslaw mieszko
miguel mihai mihail mihailo mihails mihály mikael mikail mikalai mike mikel mikhael mikhail
mikhailo mikheil mikheili mikita mikko miklos mikola mikolaj milan milen miles milo miloslaw
milosz miloš milton min mindaugas mindia ming minh miran miraslau mircea mirek mirian mirko mirlan
miron miroslav miroslaw mirza misha mitchell mitko mladen modest mohamad mohamed mohammad mohammed
mohan mohit moise moises mojzesz mordechai morgan moritz morten moses moshe mostafa mounir mourad
moustafa mscislaw mubariz muhamad muhammad muhammed muhammet muharrem mukesh mukhammad
mukhammadali mukhammadjon mukhiddin mukhtar murad murat murman murodjon murtaz musa muslim mustafa
mustapha muzaffar muzaffer mychailo mychajlo myhailo mykhail mykhailo mykhaylo mykola mykolai
mykyta myrat myron myroslav mátyás máté müslüm māris nabi nabil nabin nadav nadeem nader nadim
nadir nail naim nam namig namik napoleon narayan narcyz narek narendra naresh nariman nasir nassim
natan natanael nataniel nathan nathanael nathaniel natig natik natnael naum naveen navruz nazar
nazarii nazarij nazariy nazim nebojša neil nelson nemanja nenad neo nestor nevo ngoc ngọc nichita
nicholas nick nickolas nico nicodem nicolae nicolai nicolas nicolo nicolás niels nigel nihad nihat
nijat nikhil nikita niklas niko nikodem nikolai nikolaj nikolaos nikolas nikolaus nikolay nikoloz
nikolozi nikos nils nimrod nir niraj nirmal nithin nitin niv nizami nizar noah noam nodar nodari
nodir nodirbek nodirjon noe noel nolan norbert norberto norman novruz nozimjon nugzar nugzari
nukri nuno nur nurali nurbek nuri nuriddin nurlan nursultan nurzhan nykyta octavian octavio oded
odiljon odyseusz ofek ofer ofir ohad okan oktawian oktawiusz oktay olaf olav ole olech oleg oleh
olek oleksander oleksandr oleksii oleksij oleksiy oles olexandr olexiy olgierd olimjon oliver
olivier oliwer oliwier ollie olzhas omar omari omelian omer omri ondřej onise onufry onur oren
orest orfeusz orhan ori orion orkhan orlando oruj osama oscar oskar osman ostap osvaldo oswald
osyp otabek otar otari oton otto otton oussama ovidiu owen oybek ozan ozodbek oğuz oğuzhan oļegs
paata pablo panagiotis panashe pankaj paolo papuna parth parviz parys pascal pasha paskal pasquale
patric patricio patrick patrik patrycjusz patryk paul paulin paulius paulo pavel pavle pavlo
pavlos pavol pawan pawel pawlo pedro peleg peng petar peter petr petre petro petros petru petrus
philip philipp philippe phillip pierre pieter pietro pilip piotr plamen platon polikarp prabin
pradeep pradip prakash pramod pranav prasad prashant pratik praveen predrag prem pridon prince
prokhor przemyslaw pylyp péter qiang quang quentin rabin rachid radek radion radomil radomir
radomyr radoslav radoslaw radosz radovan radu radyslav radzimir radzislaw radzivon rafael rafail
rafal raffaele rafik ragnar rahim rahman rahul raimund rainer raja rajan rajeev rajendra rajesh
rajkumar rajmund rajnard rajner rajnhard rajnhold rajnold raju rakesh rakhman ralf ralph ram ramal
raman ramaz ramazan ramazi ramesh rami ramil ramin ramir ramiro ramiz ramon ramzan ramzes ramzi
ran randy ranjit ranjith raphael raphaël rashad rashid rasim rastsislau rasul rati ratmir rauf
raul ravan ravi ravil ravinder ravshan ravshanbek ray rayan raymond raz razmik recep reda reginald
reiner reinhard reinhold rejnold remi remigiusz remy renard renat renato rene renislaw rené resul
reuben reuven revaz revazi rey reynaldo reza rezo ricardo riccardo richard ricky rico ridvan
rienat rikardo rinat rizvan rizwan robert roberto roberts robin robinson rocco roch rodel rodion
rodolfo rodrigo roei roger rohan rohit roi roial roin roini roland rolandi rolando rolf rom romain
roman romani romeo rommel romuald ron ronald ronaldo ronen ronnie ronny rony rosario roscislaw
roshan ross rostislav rostom rostyslav rovshan roy ruben rudi rudolf ruel rufat rufin rui rumen
rupert ruslan russell rustam rustamjon rustem ruvim ruvym ryan ryhor rynat ryszard rémi rüdiger
saad saar saba sabin sabir sabri sabuhi sacha sachin sadig sadik saeed sagar sagi sahib sahil sai
said saif saiful sajan sajmon sakhib sakhil salah saleh salem sali salih salim salman salomon
salvador salvatore samandar samat sambor sameer samer samet samir samson samuel samuele samuil
samvel samy sanan sandeep sander sandesh sandip sandro sang sanjar sanjarbek sanjay sanjeev
santhosh santiago santino santosh sanzhar sarath sardor sardorbek sargis sarkhan sarkis saroj
sarvar sarvarbek sascha sasza satish saturnin saul saulius saurabh sava saveli savelii savva sayed
saša scott sean sebastian sebastiano sebastien sebastián sedat sefa seimur selim selçuk semen
semih semion semir serafim serafin serafym sercan serdar serge sergei sergej sergejs sergey
serghei sergi sergiej sergii sergij sergio sergiu sergiusz sergiy sergo serguei serhat serhii
serhij serhiy serik serkan seth sevak sevastian severin severyn sewer seweryn seymur sezer shachar
shahar shahid shahin shai shakhboz shakhin shakhzod shakir shalva shamil shane shankar sharif
shatlyk shaun shavkat shawn shay sherali sherif sherzod sherzodbek shimon shiva shlomo shmagi
shmuel shohrat shokhrukh shota shubham shuhrat shukhrat shyam siamion siarhei siegfried siegmund
siemowit siergiej silvio simbarashe simeon simion simon simone sinan singh sirojiddin slawek
slawoj slawomir slawosz slobodan sobieslaw sofian sofiane solomon son soner sonny sorin soso
soufiane spartak spencer sreejith srinivas stan stanislas stanislau stanislav stanislaw stanley
stas stavros stefan stefano stefanos steffen stepan stephan stephane stephen steve steven stiven
stoyan stsiapan stuart stéphane subash sudip sujan sukhrob suleiman suleyman suliko sulkhan sultan
suman sumit sung sunil sunny suraj suren surendra suresh surya sushil sven svetoslav sviataslau
sviatoslav svyatoslav swiatoslaw syed sylvain sylvester sylweriusz sylwester sylwin sylwiusz
symeon syriusz szabolcs szczepan szczesny szymon sándor sébastien sérgio süleyman tabriz tadei
tadeusz tadevush tafadzwa taha tahir takashi takhir takudzwa tal talgat talha tamaz tamazi tamer
tamerlan tamir tamás tanasis taner tao taras tarek tariel tarieli tarik tariq tarlan tatenda
tayfun ted teddy teimur teimuraz teimurazi telesfor telman temirlan temur temuri tengiz tengizi
teo teodor teofil terence teymur thang thanh theo theodor theodore theodoros thiago thibault
thierry thomas thorsten théo tiago tibor tien tigran tihran tikhon tim timo timofei timofey
timofii timofij timofiy timon timothy timothée timur tinashe tinotenda tobias tobiasz toby todor
toghrul tokhir tolga tom toma tomas tomasz tomek tomer tomir tomislav tomislaw tommaso tommy tomás
tomáš toni tony torben tornike torsten toyly traian travis trevor tristan trung tsikhan tsimafei
tsimur tsotne tuan tudor tuncay tural turan tuấn tyberiusz tycjan tykhon tyler tymofii tymofij
tymofiy tymon tymoteusz tymur tytus ucha udo ufuk uktam uladzimir uladzislau ulan ulf ulrich ulryk
ulugbek ulvi umar umberto umesh umid umidjon umut urban uri uriel usevalad ushangi usman ustym
utku uttam uwe uğur uǧur vadim vadims vadym vadzim vagif vahan vahe vahid vaja vakhtang vakhtangi
valdemar valentin valentino valentyn valeri valerian valeriane valerii valerij valerio valeriu
valeriy valery vali valiantsin valter van vano vardan varlam varun vasif vasil vasile vasileios
vasili vasilii vasiliy vasily vasyl vazha veaceslav vedat veniamin venkata venkatesh vepa vepkhvia
veselin veysel viachaslau viacheslav vicente victor viet viggo vignesh vijay vikas vikram viktar
viktor viktors viliam vinay vincent vincenzo vinicius vinod viorel vipin vishal vishnu vital
vitali vitalie vitalii vitalij vitaliy vitaly vito vitold vitor vittorio vitālijs vivek vlad
vladimer vladimeri vladimir vladimirs vladimír vladislav vladislavs vladlen vladyslav vladyslaw
vlas vojtěch volkan volker volodimir volodymir volodymyr vsevolod vugar vusal vyacheslav vytautas
václav văn vǎn waclaw wadim wadym wael waldemar waleed walenty walentyn walerian walerij walery
walid walter warren waseem wasilis wasyl wawrzyn wawrzyniec wayne wei wenancjusz wendelin werner
wesley wiaczeslaw wieczyslaw wienczyslaw wieslaw wiktor wilfried wilhelm wiliam wilibald willem
willi william willy wilmer wilson wincent wincenty winfried winicjusz wirgiliusz wit witali
witalij witalis witold witoslaw wladimir wladyslaw wlodzimierz wlodzislaw wojciech wojtek wolf
wolfgang wolodymyr xander xaver xavery xavier xawery xawier xin xuan xuân yacine yahor yahya yair
yakau yakiv yakov yakub yakup yakym yam yan yang yanis yaniv yann yannick yanush yaraslau yarema
yaromyr yaron yaroslav yaroslaw yash yashar yasin yasir yasser yassin yassine yauhen yauheni yavuz
yaşar yegor yehonatan yehor yehuda yeison yelisei yelysei yerbol yerlan yerzhan yevgen yevgenii
yevgeniy yevhen yevhenii yevheniy yilmaz yoav yoel yogesh yonatan yonathan yong yoram yordan yosef
yosyf yosyp yotam youcef younes yousef youssef yukhym yulian yulii yunus yuri yurii yuriy yury
yusif yusuf yusup yuval yves zaal zachar zachariasz zachary zack zafar zafer zahar zahid zaid zain
zakaria zakhar zakharii zakir zamir zaur zauri zaza zbigniew zbislaw zbyslaw zbyszek zbyszko
zdeněk zdzislaw zeeshan zeev zelimkhan zenobiusz zenon zenovii zhan ziad ziemowit zinovii zinoviy
ziv zlatan zoltan zoltán zoran zorian zsolt zurab zurabi zvi zviad zviadi zygfryd zygmunt ádám
ákos ðình ömer önder özcan özgür özkan ümit ştefan štefan željko ștefan
""".split())

# Women's names that are also the genitive of a man's name with at least 2,000 bearers.
ALSO_GENITIVE = frozenset("""\
adolfa adriana alana alberta albina aleksa aleksandra alexa alexandra alfreda aliaksandra anatola
ariela augustyna benedykta bernarda bogdana bogumila boguslawa bohdana boleslawa bronislawa
christiana czeslawa damiana damira daniela danyila denisa dominika edmunda edwarda edwina emanuela
emila emiliana ernesta erwina eryka fabiana feliksa floriana franciszka fryderyka gabriela gerarda
gracjana gustawa henryka hieronima ivana jana jaroslawa jozefa juana juliana kamila karola konrada
kornela kryspina krystiana krzysztofa leona leonarda leonida leopolda leslawa liubomyra lucjana
ludwika luisa maksymiliana marcela mariana martina michaela mieczyslawa milana mirona miroslawa
myroslava oleksandra oresta paula przemyslawa radoslawa rafaela rajmunda roberta romana romualda
ruslana ryszarda samuela seweryna slawomira stanislava stanislawa sviatoslava tadeusza teodora
valentyna vladislava vladyslava volodymyra waclawa waldemara wieslawa wladyslawa yana yaroslava
yevhena zbigniewa zdzislawa zenona zygfryda zygmunta
""".split())
