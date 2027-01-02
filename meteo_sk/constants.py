"""Static data tables: Slovak border, towns, airports, SHMU palette, Meniny, UI colors."""

# Display logical resolution (3.5" landscape)
SCREEN_W = 480
SCREEN_H = 320
NAV_H = 36
CONTENT_H = SCREEN_H - NAV_H  # 284 px

# Named view IDs
VIEW_CAMERA = 0
VIEW_PRINTER_CAM = 1
VIEW_CLOCK = 2
VIEW_CALENDAR = 3
VIEW_FLIGHTS = 4
VIEW_TAPO = 5
VIEW_SPOTIFY = 6
VIEW_WASTE = 7
VIEW_WEATHER = 8
VIEW_HOURLY = 9
VIEW_DAILY = 10
VIEW_AIR = 11
VIEW_RADAR_SK = 12
VIEW_RADAR_LOCAL = 13
VIEW_SATELLITE = 14
VIEW_MEDIA = 15
VIEW_INTERNET = 16
VIEW_ORBIT = 17
VIEW_FUEL = 18
VIEW_HOME = 19
VIEW_INBOX = 20
VIEW_TRAFFIC = 21
VIEW_RELEASES = 22
VIEW_TONIGHT = 23
VIEW_FRAME = 24
VIEW_BGG = 25
VIEW_CHESS = 26
VIEW_SOKOBAN = 27
VIEW_TIMELAPSE = 28
VIEW_LAN = 29
VIEW_COMICS = 30
VIEW_TV = 31
VIEW_PARKING = 32
VIEW_HASHI = 33
VIEW_NONOGRAM = 34

VIEW_NAMES = [
    "Kamera",      # 0
    "3D Tlač",     # 1 (Xiaomi C100 / 3D printer camera)
    "Hodiny",      # 2
    "Kalendár",    # 3 (Google Calendar iCal)
    "Flight Radar",  # 4
    "Tapo",        # 5
    "Spotify",     # 6
    "Odpad",       # 7
    "Počasie",     # 8
    "12 hodín",    # 9
    "5 dní",       # 10
    "Ovzdušie",    # 11
    "Radar SK",    # 12
    "Radar okolia",  # 13
    "Družica",     # 14
    "Filmy a seriály",  # 15
    "Internet",    # 16
    "ISS a satelity",
    "Ceny palív",
    "Domov", "Oznamy", "Doprava", "V kinách", "Večer", "Fotorámik", "Stolové hry", "Šachy", "Sokoban", "Timelapse", "Sieťový radar", "Komiksy", "TV program", "Parkovisko", "Hashi", "Nonogram",
]
VIEW_SHORT = [
    "KAM", "3D", "ČAS", "KAL", "LETY", "TAPO", "SPT", "ODP",
    "TERAZ", "12H", "5 DNÍ", "AQI", "RAD SK", "OBEC", "SAT", "TOP 48", "SIEŤ", "ISS", "PALIVÁ", "DOMOV", "OZNAMY", "CESTY", "KINO", "VEČER", "FOTO", "BGG", "ŠACH", "SOKO", "VIDEO", "LAN", "KOMIKS", "TV", "PARK", "HASHI", "NONO",
]
VIEW_COUNT = len(VIEW_NAMES)
# IDs remain stable across menu revisions. The clock opens from Home.
MENU_VERSION = 13
APP_GROUPS = (
    ("Denne", (VIEW_HOME, VIEW_CALENDAR, VIEW_INBOX, VIEW_WASTE,
               VIEW_TRAFFIC, VIEW_FUEL, VIEW_FLIGHTS, VIEW_INTERNET)),
    ("Počasie a obloha", (VIEW_WEATHER, VIEW_HOURLY, VIEW_DAILY, VIEW_AIR,
                          VIEW_RADAR_LOCAL, VIEW_RADAR_SK, VIEW_SATELLITE, VIEW_ORBIT)),
    ("Domácnosť", (VIEW_CAMERA, VIEW_PRINTER_CAM, VIEW_TIMELAPSE, VIEW_TAPO, VIEW_LAN, VIEW_FRAME)),
    ("Zábava", (VIEW_SPOTIFY, VIEW_TONIGHT, VIEW_RELEASES, VIEW_MEDIA, VIEW_BGG, VIEW_COMICS)),
    ("Hry", (VIEW_CHESS, VIEW_SOKOBAN, VIEW_PARKING, VIEW_HASHI, VIEW_NONOGRAM)),
    ("TV", (VIEW_TV,)),
)
DEFAULT_ORDER = [vid for _, group in APP_GROUPS for vid in group]


DEFAULT_FAVORITES = (VIEW_RADAR_LOCAL, VIEW_AIR, VIEW_CAMERA, VIEW_TAPO)

def favorite_views(order, selection=None):
    """At most four unique, enabled shortcuts; a deliberately empty list is valid."""
    enabled = set(order) - {VIEW_HOME, VIEW_CLOCK}
    if not isinstance(selection, list) and not isinstance(selection, tuple):
        selection = DEFAULT_FAVORITES
    return list(dict.fromkeys(v for v in selection
                              if type(v) is int and v in enabled))[:4]


def app_pages(order):
    """Keep sections for hidden apps and reordering within a section."""
    pages = [(label, [v for v in order if v in group]) for label, group in APP_GROUPS]
    pages = [(label, page) for label, page in pages if page]
    if len(order) <= 8 and (len(pages) != 1 or VIEW_CLOCK in order):
        return [("Moje aplikácie", order)]
    if [v for _, page in pages for v in page] == list(order):
        return pages
    # A custom order can mix categories. Never reorder it to fit the tabs.
    size = 8 if len(order) <= 24 else 7
    return [(f"Moje {i // size + 1}", order[i:i + size]) for i in range(0, len(order), size)]


FLIGHT_RANGES_KM = (30, 60, 120)
FLIGHT_RANGES_NM = (17, 33, 65)
MAX_FLIGHTS = 24
MAX_WASTE = 10
MAX_TAPO = 8
RADAR_HISTORY = 6

# Modern dark cockpit color palette (RGB tuples)
COL_BG       = (8, 12, 22)
COL_PANEL    = (18, 26, 42)
COL_PANEL_LT = (28, 39, 60)
COL_BORDER   = (42, 58, 86)
COL_LAND     = (20, 46, 68)
COL_GROUND   = (14, 24, 38)
COL_GRID     = (36, 52, 76)
COL_HILITE   = (48, 232, 146)
COL_LIME     = (156, 250, 56)
COL_CYAN     = (56, 214, 255)
COL_SKY      = (44, 134, 255)
COL_COLD     = (82, 184, 255)
COL_TXT      = (244, 248, 255)
COL_MUTED    = (148, 166, 194)
COL_AMBER    = (255, 198, 36)
COL_SUN      = (255, 238, 72)
COL_ORANGE   = (255, 126, 24)
COL_CORAL    = (255, 76, 86)
COL_PURPLE   = (184, 96, 255)
COL_CLOUD_LT = (218, 228, 238)
COL_CLOUD_DK = (134, 146, 164)
COL_MOON_DK  = (38, 48, 66)
COL_EDGE_SK  = (174, 216, 236)
COL_SPT      = (29, 185, 84)
COL_SPT_DIM  = (16, 56, 30)
COL_SPT_CARD = (14, 34, 24)

# SHMU CMAX dBZ color scale (0..15)
SHMU_SHADES = [
    (0, 0, 0), (4, 72, 168), (0, 108, 136), (0, 148, 104),
    (0, 192, 52), (0, 240, 4), (108, 236, 0), (232, 228, 0),
    (252, 196, 0), (252, 160, 0), (252, 92, 0), (248, 12, 0),
    (212, 8, 0), (148, 16, 0), (184, 54, 151), (244, 108, 248),
]

SHMU_ECHOES = [
    None,
    (36, 66, 140), (20, 92, 196), (0, 148, 255), (0, 214, 244),
    (0, 244, 148), (104, 252, 52), (222, 248, 28), (255, 252, 0),
    (255, 168, 18), (255, 108, 10), (255, 42, 0), (218, 12, 48),
    (178, 4, 156), (228, 92, 250), (255, 200, 255),
]

# Slovakia border polygon (Natural Earth 1:10m): (lon * 1000, (lat - 40) * 1000)
SLOVAKIA_EDGE = [
    (22540, 9072), (22521, 8993), (22449, 8971), (22412, 8888), (22369, 8856), (22366, 8794), (22331, 8756),
    (22310, 8682), (22243, 8651), (22219, 8621), (22139, 8570), (22148, 8509), (22133, 8405), (22096, 8379),
    (21929, 8373), (21789, 8336), (21728, 8341), (21622, 8430), (21592, 8493), (21522, 8500), (21499, 8535),
    (21425, 8561), (21322, 8548), (21262, 8503), (21220, 8519), (21109, 8489), (21036, 8515), (20946, 8519),
    (20800, 8569), (20511, 8534), (20482, 8526), (20482, 8479), (20421, 8429), (20324, 8280), (20272, 8252),
    (20229, 8271), (20171, 8244), (20135, 8247), (20105, 8203), (19997, 8168), (19929, 8130), (19884, 8130),
    (19822, 8158), (19776, 8150), (19774, 8186), (19757, 8200), (19687, 8197), (19623, 8227), (19514, 8204),
    (19482, 8111), (19428, 8086), (19293, 8088), (19223, 8061), (19099, 8071), (18996, 8066), (18838, 8040),
    (18794, 7993), (18743, 7971), (18749, 7871), (18816, 7833), (18768, 7822), (18693, 7778), (18553, 7793),
    (18348, 7777), (18236, 7754), (18113, 7762), (17826, 7750), (17742, 7765), (17677, 7789), (17619, 7829),
    (17573, 7830), (17527, 7872), (17472, 7889), (17338, 7999), (17185, 8020), (17148, 8005), (17070, 8036),
    (17075, 8052), (17059, 8060), (17080, 8098), (17047, 8131), (16982, 8161), (16954, 8273), (16917, 8291),
    (16902, 8339), (16844, 8366), (16865, 8458), (16947, 8540), (16948, 8623), (17025, 8746), (17099, 8806),
    (17114, 8834), (17167, 8860), (17212, 8866), (17260, 8858), (17374, 8820), (17453, 8843), (17498, 8817),
    (17535, 8813), (17727, 8863), (17796, 8921), (17860, 8922), (17879, 8934), (17914, 9010), (17959, 9022),
    (18013, 9019), (18076, 9047), (18103, 9092), (18118, 9203), (18161, 9259), (18190, 9277), (18325, 9311),
    (18385, 9342), (18388, 9390), (18417, 9385), (18515, 9441), (18536, 9482), (18636, 9497), (18733, 9480),
    (18792, 9510), (18932, 9504), (18961, 9493), (18962, 9389), (19007, 9388), (19068, 9406), (19106, 9391),
    (19142, 9394), (19173, 9402), (19189, 9442), (19209, 9445), (19234, 9507), (19265, 9521), (19340, 9529),
    (19443, 9602), (19505, 9563), (19557, 9454), (19635, 9441), (19627, 9402), (19706, 9388), (19769, 9393),
    (19790, 9309), (19780, 9293), (19809, 9271), (19748, 9206), (19786, 9188), (19854, 9191), (19906, 9223),
    (19938, 9225), (20050, 9173), (20070, 9183), (20086, 9243), (20136, 9309), (20160, 9306), (20207, 9334),
    (20284, 9339), (20318, 9392), (20422, 9383), (20422, 9400), (20438, 9403), (20544, 9371), (20605, 9400),
    (20690, 9401), (20778, 9331), (20849, 9321), (20919, 9290), (20964, 9308), (21017, 9352), (21073, 9357),
    (21069, 9381), (21033, 9400), (21054, 9414), (21125, 9424), (21173, 9398), (21194, 9401), (21261, 9449),
    (21428, 9410), (21620, 9423), (21659, 9402), (21692, 9402), (21758, 9349), (21820, 9377), (21964, 9309),
    (21993, 9278), (22012, 9211), (22041, 9197), (22156, 9172), (22198, 9172), (22216, 9140), (22339, 9126),
    (22390, 9093), (22540, 9072),
]

TOWNS = [
    ("BA", 48.148, 17.108), ("TT", 48.38, 17.59), ("NR", 48.31, 18.085), ("TN", 48.895, 18.04),
    ("ZA", 49.223, 18.74), ("BB", 48.74, 19.15), ("PP", 49.06, 20.30), ("KE", 48.72, 21.26),
    ("PO", 49.00, 21.24), ("LC", 48.33, 19.66), ("MI", 48.75, 21.92), ("KN", 47.76, 18.13),
    ("MA", 48.44, 17.02), ("SE", 48.68, 17.37), ("PN", 48.59, 17.83), ("PD", 48.77, 18.63),
    ("LV", 48.22, 18.60), ("NZ", 47.99, 18.16), ("DS", 47.99, 17.62), ("MT", 49.06, 18.92),
    ("CA", 49.44, 18.79), ("DK", 49.21, 19.30), ("LM", 49.08, 19.61), ("RK", 49.08, 19.30),
    ("BR", 48.805, 19.64), ("ZV", 48.58, 19.13), ("RS", 48.38, 20.02), ("RV", 48.66, 20.53),
    ("SN", 48.94, 20.56), ("SL", 49.30, 20.69), ("BJ", 49.29, 21.27), ("HE", 48.935, 21.91),
    ("VT", 48.89, 21.68), ("TV", 48.63, 21.72), ("SK", 49.305, 21.57), ("SV", 48.99, 22.15),
]

AIRPORTS = [
    ("BTS", 48.1702, 17.2127), ("VIE", 48.1103, 16.5697), ("PZY", 48.6252, 17.8284),
    ("SLD", 48.6378, 19.1341), ("ILZ", 49.2315, 18.6135), ("TAT", 49.0736, 20.2411),
    ("KSC", 48.6631, 21.2411), ("BRQ", 49.1513, 16.6944), ("BUD", 47.4369, 19.2556),
]

KNOWN_PLACES = {
    "hamuliakovo": (48.0439, 17.2533),
    "prievidza": (48.7713888889, 18.6241666667),
    "bratislava": (48.1486, 17.1077),
    "senec": (48.2195, 17.4004),
    "kosice": (48.7164, 21.2611),
}

# Slovak name days (366 days including Feb 29, full UTF-8 Slovak diacritics!)
MENINY_SK = [
    # Január (31)
    "Nový rok", "Alexandra", "Daniela", "Drahoslav", "Andrea", "Antónia", "Bohuslava", "Severín",
    "Alexej", "Dáša", "Malvína", "Ernest", "Rastislav", "Radovan", "Dobroslav", "Kristína",
    "Nataša", "Bohdana", "Drahomíra", "Dalibor", "Vincent", "Zora", "Miloš", "Timotej",
    "Gejza", "Tamara", "Bohuš", "Alfonz", "Gašpar", "Ema", "Emil",
    # Február (29)
    "Tatiana", "Erik", "Blažej", "Veronika", "Agáta", "Dorota", "Vanda", "Zoja",
    "Zdenko", "Gabriela", "Dezider", "Perla", "Arpád", "Valentín", "Pravoslav", "Ida / Liana",
    "Miloslava", "Jaromír", "Vlasta", "Lívia", "Eleonóra", "Etela", "Roman", "Matej",
    "Frederik", "Viktor", "Alexander", "Zlatica", "Radomír",
    # Marec (31)
    "Albín", "Anežka", "Bohumil", "Kazimír", "Fridrich", "Radoslav", "Tomáš", "Alan",
    "Františka", "Bruno", "Angela", "Gregor", "Vlastimil", "Matilda", "Svetlana", "Boleslav",
    "Ľubica", "Eduard", "Jozef", "Víťazoslav", "Blahoslav", "Beňadik", "Adrián", "Gabriel",
    "Marián", "Emanuel", "Alena", "Soňa", "Miroslav", "Vieroslava", "Benjamín",
    # Apríl (30)
    "Hugo", "Zita", "Richard", "Izidor", "Miroslava", "Irena", "Zoltán", "Albert",
    "Milena", "Igor", "Július", "Estera", "Aleš", "Justína", "Fedor", "Dana",
    "Rudolf", "Valér", "Jela", "Marcel", "Ervín", "Slavomír", "Vojtech", "Juraj",
    "Marek", "Jaroslava", "Jaroslav", "Jarmila", "Lea", "Anastázia",
    # Máj (31)
    "1. máj", "Žigmund", "Galina", "Florián", "Lesana", "Hermína", "Monika", "Ingrida",
    "Roland", "Viktória", "Blažena", "Pankrác", "Servác", "Bonifác", "Žofia", "Svetozár",
    "Gizela", "Viola", "Gertrúda", "Bernard", "Zina", "Júlia", "Želmíra", "Ela",
    "Urban", "Dušan", "Iveta", "Viliam", "Vilma", "Ferdinand", "Petronela",
    # Jún (30)
    "Žaneta", "Xénia", "Karolína", "Lenka", "Laura", "Norbert", "Róbert", "Medard",
    "Stanislava", "Margaréta", "Dobroslava", "Zlatko", "Anton", "Vasil", "Vít", "Blanka",
    "Adolf", "Vratislav", "Alfréd", "Valéria", "Alojz", "Paulína", "Sidónia", "Ján",
    "Tadeáš", "Adriána", "Ladislav", "Beáta", "Peter / Pavol", "Melánia",
    # Júl (31)
    "Diana", "Berta", "Miloslav", "Prokop", "Cyril / Metod", "Patrik", "Oliver", "Ivan",
    "Lujza", "Amália", "Milota", "Nina", "Margita", "Kamil", "Henrich", "Drahomír",
    "Bohuslav", "Kamila", "Dušana", "Iľja", "Daniel", "Magdaléna", "Oľga", "Vladimír",
    "Jakub", "Anna", "Božena", "Krištof", "Marta", "Libuša", "Ignác",
    # August (31)
    "Božidara", "Gustáv", "Jerguš", "Dominik", "Hortenzia", "Jozefína", "Štefánia", "Oskar",
    "Ľubomíra", "Vavrinec", "Zuzana", "Darina", "Ľubomír", "Mojmír", "Marcela", "Leonard",
    "Milica", "Elena", "Lýdia", "Anabela", "Jana", "Tichomír", "Filip", "Bartolomej",
    "Ľudovít", "Samuel", "Silvia", "Augustín", "Nikola", "Ružena", "Nora",
    # September (30)
    "Drahoslava", "Linda", "Belo", "Rozália", "Regína", "Alica", "Marianna", "Miriama",
    "Martina", "Oleg", "Bystrík", "Mária", "Ctibor", "Ľudomil", "Jolana", "Ľudmila",
    "Olympia", "Eugénia", "Konštantín", "Ľuboslav", "Matúš", "Móric", "Zdenka", "Ľuboš",
    "Vladislav", "Edita", "Cyprián", "Václav", "Michal", "Jarolím",
    # Október (31)
    "Arnold", "Levoslav", "Stela", "František", "Viera", "Natália", "Eliška", "Brigita",
    "Dionýz", "Slavomíra", "Valentína", "Maximilián", "Koloman", "Boris", "Terézia", "Vladimíra",
    "Hedviga", "Lukáš", "Kristián", "Vendelín", "Uršuľa", "Sergej", "Alojzia", "Kvetoslava",
    "Aurel", "Demeter", "Sabína", "Dobromila", "Klára", "Šimon", "Aurélia",
    # November (30)
    "Denis", "Dušičky", "Hubert", "Karol", "Imrich", "Renáta", "René", "Bohumír",
    "Teodor", "Tiber", "Martin", "Svätopluk", "Stanislav", "Irma", "Leopold", "Agnesa",
    "Klaudia", "Eugen", "Alžbeta", "Félix", "Elvíra", "Cecília", "Klement", "Emília",
    "Katarína", "Kornel", "Milan", "Henrieta", "Vratko", "Ondrej",
    # December (31)
    "Edmund", "Bibiána", "Oldrich", "Barbora", "Oto", "Mikuláš", "Ambróz", "Marína",
    "Izabela", "Radúz", "Hilda", "Otília", "Lucia", "Branislava", "Ivica", "Albína",
    "Kornélia", "Sláva", "Judita", "Dagmara", "Bohdan", "Adela", "Nadežda", "Adam / Eva",
    "Vianoce", "Štefan", "Filoména", "Ivana", "Milada", "Dávid", "Silvester",
]

_MONTH_OFFSETS = (0, 31, 60, 91, 121, 152, 182, 213, 244, 274, 305, 335)


def get_meniny_sk(month: int, day: int) -> str:
    if not (1 <= month <= 12 and 1 <= day <= 31):
        return ""
    idx = _MONTH_OFFSETS[month - 1] + (day - 1)
    return MENINY_SK[idx] if 0 <= idx < len(MENINY_SK) else ""


WEEKDAYS_SK = ("NE", "PO", "UT", "ST", "ŠT", "PI", "SO")
WEEKDAYS_SK_FULL = ("Nedeľa", "Pondelok", "Utorok", "Streda", "Štvrtok", "Piatok", "Sobota")


def weekday_sk(py_weekday: int, full: bool = False) -> str:
    """Convert Python weekday (0=Mon..6=Sun) to Slovak name."""
    # Map 0=Mon..5=Sat -> 1..6, 6=Sun -> 0
    idx = (py_weekday + 1) % 7
    return WEEKDAYS_SK_FULL[idx] if full else WEEKDAYS_SK[idx]


def wmo_label_sk(wmo: int, is_day: bool = True) -> str:
    if wmo == 0:
        return "Jasno" if is_day else "Jasná noc"
    if wmo <= 2:
        return "Polojasno"
    if wmo == 3:
        return "Zamračené"
    if wmo in (45, 48):
        return "Hmla"
    if 51 <= wmo <= 57:
        return "Mrholenie"
    if 61 <= wmo <= 65:
        return "Silný dážď" if wmo == 65 else "Dážď"
    if 66 <= wmo <= 67:
        return "Mrznúci dážď"
    if 71 <= wmo <= 77:
        return "Sneženie"
    if 80 <= wmo <= 82:
        return "Prehánky"
    if 85 <= wmo <= 86:
        return "Snehové prehánky"
    if wmo >= 95:
        return "Búrka"
    return "Oblačno"


def wind_dir_sk(deg: int) -> str:
    dirs = ("S", "SV", "V", "JV", "J", "JZ", "Z", "SZ")
    return dirs[((int(deg) + 22) // 45) & 7]


def aqi_info_sk(aqi: int) -> tuple[str, tuple[int, int, int]]:
    if aqi <= 20:
        return ("Výborné", COL_HILITE)
    if aqi <= 40:
        return ("Dobré", COL_LIME)
    if aqi <= 60:
        return ("Stredné", COL_AMBER)
    if aqi <= 80:
        return ("Zhoršené", COL_ORANGE)
    if aqi <= 100:
        return ("Zlé", COL_CORAL)
    return ("Veľmi zlé", COL_PURPLE)


def uv_color(uv: float) -> tuple[int, int, int]:
    if uv < 3.0:
        return COL_HILITE
    if uv < 6.0:
        return COL_AMBER
    if uv < 8.0:
        return COL_ORANGE
    if uv < 11.0:
        return COL_CORAL
    return COL_PURPLE


def temp_color(temp_c: float) -> tuple[int, int, int]:
    if temp_c <= 0.0:
        return COL_COLD
    if temp_c <= 8.0:
        return COL_CYAN
    if temp_c <= 18.0:
        return COL_HILITE
    if temp_c <= 26.0:
        return COL_AMBER
    return COL_CORAL


POLLEN_NAMES_SK = ("Žiadny", "Jelša", "Breza", "Trávy", "Palina")

WASTE_KINDS = {
    0: ("ZKO komunál", "ZKO", (190, 200, 214), (58, 66, 78)),
    1: ("Plasty / kovy", "Plasty", COL_SUN, (168, 128, 14)),
    2: ("Papier", "Papier", COL_CYAN, (24, 92, 160)),
    3: ("BIO odpad", "BIO", (226, 152, 76), (108, 62, 26)),
    4: ("Sklo", "Sklo", COL_HILITE, (22, 118, 66)),
}
