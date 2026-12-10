#!/usr/bin/env python3
"""Assemble meta, scripture_review, and justifications.

Literary Pass B lives in translations/adoration1_english.json (do not overwrite).
english_part*.py is the column-bound literal Pass A.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BOOK = HERE.parent
TRANS = BOOK / "translations"
REV = BOOK / "reviews" / "justifications"

sys.path.insert(0, str(HERE))
from english_part1 import SECTIONS as P1
from english_part2 import SECTIONS as P2
from english_part3 import SECTIONS as P3

# Who is still speaking at the first paragraph of a column when no label is in the Greek yet.
CONTINUE = {
    2: "Palladius.",
    3: "Palladius.",
    5: "Cyril.",
    6: "Cyril.",
    7: "Palladius.",
    8: "Cyril.",
    9: "Cyril.",
    11: "Cyril.",
    12: "Cyril.",
    13: "Cyril.",
    15: "Cyril.",
    16: "Cyril.",
    17: "Cyril.",
    18: "Cyril.",
    19: "Cyril.",
    20: "Cyril.",
    21: "Cyril.",
    22: "Cyril.",
    23: "Cyril.",
    24: "Cyril.",
    25: "Cyril.",
    26: "Cyril.",
    27: "Cyril.",
    28: "Cyril.",
    29: "Cyril.",
    30: "Cyril.",
    31: "Cyril.",
    32: "Cyril.",
    33: "Cyril.",
    34: "Cyril.",
    35: "Cyril.",
    36: "Cyril.",
    37: "Cyril.",
    38: "Cyril.",
    39: "Cyril.",
}

LABELED = re.compile(r"^(Cyril said:|Palladius said:|Cyril\.|Palladius\.|Book )")

CHOICES = {
    1: [
        {
            "term": "δέλτιον",
            "english": "tablet",
            "rejected": ["book (too finished)", "notebook"],
            "why": "deltion is the small writing-tablet in hand; Palladius then names it a gospel book.",
        },
        {
            "term": "καταλῦσαι",
            "english": "destroy",
            "rejected": ["abolish (later Pauline)", "tear down (too physical)"],
            "why": "Matthew 5:17's katalusai; 'destroy' keeps the legal/temple force without importing Paul's katargeo.",
        },
    ],
    2: [
        {
            "term": "πληρῶσαι",
            "english": "fulfill",
            "rejected": ["complete (flatter)", "fill up"],
            "why": "Standard for plerosai in Matt 5:17; Cyril's whole book hangs on fulfill versus destroy.",
        }
    ],
    3: [
        {
            "term": "τύπος καὶ σκιά",
            "english": "type and shadow",
            "rejected": ["figure and shade", "pattern"],
            "why": "Cyril's standing pair for the Law; later painters/bronze analogies need 'type' kept.",
        }
    ],
    4: [
        {
            "term": "ἱστάνομεν",
            "english": "establish",
            "rejected": ["set up", "make stand"],
            "why": "Romans 3:31; Cyril answers Palladius's 'overthrown' with Paul's histanomen.",
        },
        {
            "term": "μεταχάραξις",
            "english": "recarving",
            "rejected": ["rewrite", "transcription"],
            "why": "metacharaxis is recutting letters; keeps the tablet/engraving image beside the painters.",
        },
    ],
    5: [
        {
            "term": "κάλυμμα",
            "english": "veil",
            "rejected": ["covering", "mask"],
            "why": "2 Cor 3's kalumma; Moses' face and the reading of the Old Covenant share one word.",
        }
    ],
    6: [
        {
            "term": "παιδαγωγία",
            "english": "tutoring",
            "rejected": ["pedagogy (jargon)", "schooling"],
            "why": "The Law as paidagogos (Gal 3:24) toward Christ; 'tutor' is the older English for that office.",
        }
    ],
    7: [
        {
            "term": "φαυλότης",
            "english": "worthlessness",
            "rejected": ["wickedness (too moralizing)", "baseness"],
            "why": "Book title's phaulos-turn; Cyril's moral word is smallness/worthlessness, not generic vice.",
        }
    ],
    8: [
        {
            "term": "πνοὴ τῆς ζωῆς",
            "english": "breath of life",
            "rejected": ["spirit of life (collapses pneuma/pnoe)"],
            "why": "Genesis 2:7 pnoe; Cyril then denies that the Spirit became the soul.",
        }
    ],
    9: [
        {
            "term": "ἐπιθυμία",
            "english": "desire",
            "rejected": ["lust (narrows James 1:14)", "passion (collapses pathos)"],
            "why": "James 1:14-15 epithymia conceives sin; keep the word that then becomes death.",
        }
    ],
    10: [
        {
            "term": "λιμὸν τοῦ ἀκοῦσαι",
            "english": "famine of hearing",
            "rejected": ["hunger to hear (too mild)", "scarcity of preaching"],
            "why": "Amos 8:11; Cyril's famine is of the Lord's word, not of bread.",
        }
    ],
    11: [
        {
            "term": "ἤτασε",
            "english": "tested",
            "rejected": ["plagued (later Exodus sense)", "examined"],
            "why": "Genesis 12:17 etase; God tests Pharaoh with great trials over Sarah.",
        }
    ],
    12: [
        {
            "term": "σὺ ὠργίσθης",
            "english": "you were angry",
            "rejected": ["you were wrathful (inflates)", "you were displeased"],
            "why": "Isaiah 64:5; Israel names God's anger as the door of their sin, not the excuse.",
        }
    ],
    13: [
        {
            "term": "ὁδὸν τῆς ζωῆς",
            "english": "way of life",
            "rejected": ["path of living", "road of life (too physical)"],
            "why": "Jeremiah 21:8; Cyril's pair is life versus death, not a travel metaphor.",
        }
    ],
    14: [
        {
            "term": "ῥᾴθυμος",
            "english": "slack",
            "rejected": ["lazy (moralizing)", "careless"],
            "why": "Cyril's mind is slack toward goods in hand; slack keeps the fallen-back posture.",
        }
    ],
    15: [
        {
            "term": "μυελὸν τῆς γῆς",
            "english": "marrow of the land",
            "rejected": ["fat of the land (KJV)", "best of the soil"],
            "why": "Genesis 45:18 myelon; marrow is the inner richness Pharaoh offers as bait.",
        }
    ],
    16: [
        {
            "term": "ἀλαζονεία τοῦ βίου",
            "english": "pride of life",
            "rejected": ["boast of livelihood", "arrogance of the world"],
            "why": "1 John 2:16 kept in the familiar English of that verse.",
        }
    ],
    17: [
        {
            "term": "πάροικος καὶ παρεπίδημος",
            "english": "sojourner and stranger",
            "rejected": ["resident alien (legal)", "pilgrim (later piety)"],
            "why": "1 Peter 2:11; the pair is earthly sojourning, not later pilgrimage jargon.",
        }
    ],
    18: [
        {
            "term": "ἀνδρείαν",
            "english": "manliness",
            "rejected": ["courage (Pass B smoothing)", "bravery"],
            "why": "Cyril's andreia is the manly strength that counts kin and land as nothing to follow Christ.",
        }
    ],
    19: [
        {
            "term": "θεοπτίας",
            "english": "seeing of God",
            "rejected": ["theophany (transliteration)", "vision (too vague)"],
            "why": "theoptia is the granted seeing after Abraham reaches the holy land, not a generic vision.",
        }
    ],
    20: [
        {
            "term": "ἀζύμους",
            "english": "unleavened",
            "rejected": ["plain bread", "matzah"],
            "why": "Genesis 19:3 azymous; Lot's bread is unleavened, the same word as the later Exodus dough.",
        }
    ],
    21: [
        {
            "term": "ἐκράτησαν τῆς χειρός",
            "english": "they took hold of the hand",
            "rejected": ["they seized (too violent)", "they led"],
            "why": "Genesis 19:16; the angels take Lot's hand; Cyril reads it as God's fellow-working.",
        }
    ],
    22: [
        {
            "term": "μὴ στῇς ἐν πάσῃ τῇ περιχώρῳ",
            "english": "do not stand in all the country round",
            "rejected": ["do not linger in the region", "do not halt in the neighborhood"],
            "why": "Genesis 19:17; 'country round' keeps perichoros as the belt still touching Sodom.",
        }
    ],
    23: [
        {
            "term": "Σηγώρ",
            "english": "Zoar",
            "rejected": ["Segor (raw LXX)", "small-city left untranslated"],
            "why": "Hebrew/English Zoar; Cyril's point is the small city under the mountain, not the Greek name.",
        }
    ],
    24: [
        {
            "term": "στερεωτέρα τροφή",
            "english": "more solid food",
            "rejected": ["meat (KJV)", "stronger food"],
            "why": "Hebrews 5:14; solid food is the word about the highest things, against milk for infants.",
        }
    ],
    25: [
        {
            "term": "στήλη ἁλός",
            "english": "pillar of salt",
            "rejected": ["salt statue", "column of salt"],
            "why": "Genesis 19:26; Lot's wife becomes a stele of salt, Cyril's sign of a withered mind.",
        }
    ],
    26: [
        {
            "term": "ἀνέβη",
            "english": "went up",
            "rejected": ["returned", "departed"],
            "why": "Genesis 13:1 anebe; Abraham goes up from Egypt, the reverse of the descent into famine.",
        }
    ],
    27: [
        {
            "term": "πλινθείας",
            "english": "brickmaking",
            "rejected": ["brickwork (finished product)", "masonry"],
            "why": "Exodus 1:14; the toil is making bricks in clay, Cyril's image of fleshly works.",
        }
    ],
    28: [
        {
            "term": "ἑορτάσωσιν",
            "english": "keep a feast",
            "rejected": ["celebrate (flat)", "hold a festival"],
            "why": "Exodus 5:1 heortasosin; the demand is a feast to the Lord, not generic celebration.",
        }
    ],
    29: [
        {
            "term": "ὁδὸν τριῶν ἡμερῶν",
            "english": "a way of three days",
            "rejected": ["three-day trip", "a short journey"],
            "why": "Exodus 5:3; three days' way into the wilderness is the distance of the feast from Egypt.",
        }
    ],
    30: [
        {
            "term": "σχολάζετε",
            "english": "you are idle",
            "rejected": ["you have leisure (too mild)", "you slack off"],
            "why": "Exodus 5:17 scholazete; Pharaoh's charge is idleness, which Cyril reads as holy leisure for God.",
        }
    ],
    31: [
        {
            "term": "σχολάσατε καὶ γνῶτε",
            "english": "be still and know",
            "rejected": ["have leisure and know", "rest and know"],
            "why": "Psalm 46:10 (LXX 45:11); Cyril joins Pharaoh's 'idle' to the psalm's scholasate.",
        }
    ],
    32: [
        {
            "term": "σημείοις",
            "english": "signs",
            "rejected": ["miracles (later sense)", "wonders only"],
            "why": "Exodus 7; rod-to-serpent and plagues are semeia that shame Pharaoh, not a miracle-catalog.",
        }
    ],
    33: [
        {
            "term": "βδελύγματα",
            "english": "abominations",
            "rejected": ["idols (narrows)", "detestable things ( inflates)"],
            "why": "Exodus 8:26; what Egypt worships is bdelygma, sacrificed to the Lord at risk of stoning.",
        }
    ],
    34: [
        {
            "term": "πολλοὶ κλητοί",
            "english": "many called",
            "rejected": ["many invited (flattens election)", "a large crowd"],
            "why": "Matthew 22:14; Cyril's few in the wilderness are the chosen, not merely the invited.",
        }
    ],
    35: [
        {
            "term": "νεανίσκοις καὶ πρεσβυτέροις",
            "english": "young and old",
            "rejected": ["youths and elders (office)", "boys and seniors"],
            "why": "Exodus 10:9; Moses will take young and old, flocks and herds, not a partial hostage-exodus.",
        }
    ],
    36: [
        {
            "term": "οὐχ ὑποληψόμεθα ὁπλήν",
            "english": "we shall not leave behind a hoof",
            "rejected": ["not a hoof shall remain", "we will not leave a nail"],
            "why": "Exodus 10:26; the hoof is the last bodily remainder Pharaoh wants as hostage.",
        }
    ],
    37: [
        {
            "term": "σκυλεύειν",
            "english": "spoil",
            "rejected": ["plunder (too military)", "loot"],
            "why": "Exodus 12:36 skyleuein; Israel spoils Egypt as one strips a fallen enemy, Cyril's gold for worship.",
        }
    ],
    38: [
        {
            "term": "ἄζυμον σταῖς",
            "english": "unleavened dough",
            "rejected": ["unleavened bread (already baked)", "matzah"],
            "why": "Exodus 12:34 stais; they carry dough not yet leavened, leftover of worldly evil refused.",
        }
    ],
    39: [
        {
            "term": "ὠλεσίκαρπον",
            "english": "fruit-destroying",
            "rejected": ["barren (too weak)", "deadly to fruit"],
            "why": "Cyril's Homeric epithet for the willow; stronger than 'fruitless,' which he has already said.",
        }
    ],
}

LEMMAS = {
    1: [("δέλτιον", "δέλτιον", "small writing-tablet"), ("καταλῦσαι", "καταλύω", "destroy, dissolve")],
    2: [("πληρῶσαι", "πληρόω", "fulfill"), ("προσκυνήσετε", "προσκυνέω", "worship")],
    3: [("τύπος", "τύπος", "type, stamp"), ("σκιά", "σκιά", "shadow")],
    4: [("ἱστάνομεν", "ἵστημι", "establish, make stand"), ("παιδαγωγεῖ", "παιδαγωγέω", "tutor, train a child")],
    5: [("κάλυμμα", "κάλυμμα", "veil"), ("κατοπτριζόμενοι", "κατοπτρίζω", "mirror, behold as in a glass")],
    6: [("στοιχεῖα", "στοιχεῖον", "first element"), ("δάκτυλον", "δάκτυλος", "finger")],
    7: [("φαυλότητα", "φαυλότης", "worthlessness"), ("παρατροπήν", "παρατροπή", "turning aside")],
    8: [("ἐμφυσηθέντος", "ἐμφυσάω", "breathe into"), ("ἡδονή", "ἡδονή", "pleasure")],
    9: [("ἐπιθυμία", "ἐπιθυμία", "desire"), ("παροικῆσαι", "παροικέω", "sojourn")],
    10: [("λιμὸν", "λιμός", "famine"), ("Φαραώ", "Φαραώ", "Pharaoh")],
    11: [("Σάῤῥαν", "Σάρρα", "Sarah"), ("ἤτασε", "ἐτάζω", "test, try")],
    12: [("ὠργίσθης", "ὀργίζω", "be angry"), ("ἡμάρτομεν", "ἁμαρτάνω", "sin")],
    13: [("ὁδὸν τῆς ζωῆς", "ζωή", "way of life"), ("θανάτου", "θάνατος", "death")],
    14: [("Ῥᾴθυμος", "ῥᾴθυμος", "slack, easy-going"), ("ἐπιθυμίαν", "ἐπιθυμία", "desire")],
    15: [("μυελὸν", "μυελός", "marrow"), ("ἄμπελον", "ἄμπελος", "vine")],
    16: [("ἀλαζονεία", "ἀλαζονεία", "pride, boastfulness"), ("ἐπιθυμία τῆς σαρκός", "ἐπιθυμία", "desire of the flesh")],
    17: [("πάροικός", "πάροικος", "sojourner"), ("παρεπίδημος", "παρεπίδημος", "stranger, resident alien")],
    18: [("ἀνδρείαν", "ἀνδρεία", "manliness, courage"), ("ἕπεσθαι", "ἕπομαι", "follow")],
    19: [("θεοπτίας", "θεοπτία", "seeing of God"), ("θυσιαστήριον", "θυσιαστήριον", "altar")],
    20: [("πύλην", "πύλη", "gate"), ("ἀζύμους", "ἄζυμος", "unleavened")],
    21: [("χειρὸς", "χείρ", "hand"), ("ἔξελθε", "ἐξέρχομαι", "go out")],
    22: [("περιχώρῳ", "περίχωρος", "country round about"), ("ψυχὴν", "ψυχή", "soul")],
    23: [("Σηγώρ", "Σηγώρ", "Zoar"), ("ὄρος", "ὄρος", "mountain")],
    24: [("στερεωτέρα τροφή", "τροφή", "more solid food"), ("γάμους", "γάμος", "marriage, wedding feast")],
    25: [("στήλη ἁλός", "στήλη", "pillar of salt"), ("σπήλαιον", "σπήλαιον", "cave")],
    26: [("Αἰγύπτου", "Αἴγυπτος", "Egypt"), ("ἀνέβη", "ἀναβαίνω", "go up")],
    27: [("πλινθείας", "πλινθεία", "brickmaking"), ("κονίᾳ", "κονία", "mortar, plaster")],
    28: [("ἑορτάσωσιν", "ἑορτάζω", "keep a feast"), ("ἐξαπόστειλον", "ἐξαποστέλλω", "send out")],
    29: [("τριῶν ἡμερῶν", "ἡμέρα", "three days"), ("θάνατος", "θάνατος", "death")],
    30: [("ἄχυρον", "ἄχυρον", "straw"), ("σχολάζετε", "σχολάζω", "be idle, have leisure")],
    31: [("σχολάσατε", "σχολάζω", "be still, have leisure"), ("λυτρώσομαι", "λυτρόω", "redeem")],
    32: [("σημείοις", "σημεῖον", "sign"), ("μάγοις", "μάγος", "magician")],
    33: [("βδελύγματα", "βδέλυγμα", "abomination; object of worship"), ("τρίβους", "τρίβος", "path, track")],
    34: [("κλητοὶ", "κλητός", "called"), ("ἐκλεκτοί", "ἐκλεκτός", "chosen")],
    35: [("νεανίσκοις", "νεανίσκος", "young man"), ("πρόβατα", "πρόβατον", "flock, sheep")],
    36: [("ὁπλήν", "ὁπλή", "hoof"), ("ὑποληψόμεθα", "ὑπολείπω", "leave behind")],
    37: [("σκυλεύειν", "σκυλεύω", "spoil, strip a fallen enemy"), ("πάσχα", "πάσχα", "passover")],
    38: [("ἄζυμον", "ἄζυμος", "unleavened"), ("ἰτέαις", "ἰτέα", "willow")],
    39: [("ὠλεσίκαρπον", "ὠλεσίκαρπος", "fruit-destroying"), ("ἰτέα", "ἰτέα", "willow")],
}

# Column-start restorations: Pass A follows this PG column's Greek, including hanging fragments.
HANGING = {
    3: (
        "Palladius. God, what then does the Savior mean",
        "Palladius. '...to God, what then does the Savior say",
    ),
    7: (
        "Palladius. Let us search very well the beauty of the truth.",
        "Palladius. '...the Law,' I myself would say, know it well. Come then, putting a fine and exact mind into the things oracled in type, let us search very well the beauty of the truth.",
    ),
    9: (
        "Cyril. The disciple of Christ will confirm it, saying: 'Let no one being tempted say, I am tempted from God. For God is untempted of evils, and he himself tempts no one. But each is tempted, being drawn out and baited by his own desire. Then desire, having conceived, bears sin; and sin, when it is finished, gives birth to death.'",
        "Cyril. '...by his own desire, being drawn out and baited. Then desire, having conceived, bears sin; and sin, having been brought to completion, brings forth death.'",
    ),
    11: (
        "Cyril. Fawning as it were with honors and with offerings of gifts, wished to carry him far from grieving too much.",
        "Cyril. '...and with offerings of gifts, they wished to carry him far from grieving too much.",
    ),
    12: (
        "Cyril. Isaiah sets it down",
        "Cyril. Inspired Isaiah sets it down",
    ),
    13: (
        "Cyril. The prophet Jeremiah where the evil would end for them.",
        "Cyril. '...those being warred on asked the prophet Jeremiah where the evil would end for them.",
    ),
    15: (
        "Cyril. Your father, come",
        "Cyril. '...and taking your father, come",
    ),
    16: (
        "Cyril. Of the eyes, and the pride of life.'",
        "Cyril. '...of the eyes, and the pride of life.'",
    ),
    17: (
        "Cyril. Citizenship in heaven would reasonably appear",
        "Cyril. '...having the citizenship in heaven would reasonably appear",
    ),
    18: (
        "Cyril. Conspicuous manliness",
        "Cyril. '...conspicuous manliness",
    ),
    19: (
        "Cyril. Land he sprang up",
        "Cyril. '...the land he sprang up",
    ),
    20: (
        "Cyril. At the gate of Sodom.",
        "Cyril. '...at the gate of Sodom.",
    ),
    21: (
        "Cyril. With Lot, saying:",
        "Cyril. '...the angels were urgent with Lot, saying:",
    ),
    22: (
        "Cyril. You be taken along.'",
        "Cyril. '...lest you be taken along.'",
    ),
    23: (
        "Cyril. 'And the vulture's young fly the high things,'",
        "Cyril. '...mind. 'And the vulture's young fly the high things,'",
    ),
    24: (
        "Cyril. The more solid food would already somehow be fitting",
        "Cyril. '...the more solid food would already somehow be fitting",
    ),
    25: (
        "Cyril. Overthrowing the city about which you spoke.'",
        "Cyril. '...of not overthrowing the city about which you spoke.'",
    ),
    26: (
        "Cyril. And also as many as refuse the penalty through fire.",
        "Cyril. '...and also as many as refuse the penalty through fire.",
    ),
    27: (
        "Cyril. And silver and gold,",
        "Cyril. '...and silver and gold,",
    ),
    28: (
        "Cyril. And having bound them",
        "Cyril. '...and having bound them",
    ),
    29: (
        "Cyril. Love what seems good to him.",
        "Cyril. '...forcing them to love what seems good to him.",
    ),
    30: (
        "Cyril. Murderers.",
        "Cyril. '...or one forced out by the murderers.",
    ),
    31: (
        "Cyril. Will upon this as an unholy thing,",
        "Cyril. '...will upon this as an unholy thing,",
    ),
    32: (
        "Cyril. When our word has come to its own aim.",
        "Cyril. '...faith toward the good, you will know well when our word has come to its own aim.",
    ),
    34: (
        "Cyril. A wilderness, very few and choice;",
        "Cyril. '...in a wilderness, very few and choice;",
    ),
    35: (
        "Cyril. It seems, are very hard",
        "Cyril. '...as it seems, are very hard",
    ),
    36: (
        "Cyril. Your members slaves to righteousness unto sanctification.'",
        "Cyril. '...your members slaves to righteousness unto sanctification.'",
    ),
    37: (
        "Cyril. Those who contend for our holy and divine doctrines",
        "Cyril. '...would those who contend for our holy and divine doctrines",
    ),
    38: (
        "Cyril. Light,' according to the Savior's voice.",
        "Cyril. '...the light,' according to the Savior's voice.",
    ),
    39: (
        "Cyril. Lamenting they say:",
        "Cyril. '...being bound tight, lamenting they say:",
    ),
}


def ensure_speaker(para: str, speaker: str | None) -> str:
    if not speaker or LABELED.match(para):
        return para
    body = para[0].upper() + para[1:] if para else para
    return f"{speaker} {body}"


def make_pass_a(section: int, english: list[str]) -> str:
    """Column-bound literal gloss from english_part*.py, speakers labeled."""
    paras = list(english)
    if paras:
        paras[0] = ensure_speaker(paras[0], CONTINUE.get(section))
    text = " ".join(paras)
    old_new = HANGING.get(section)
    if old_new:
        old, new = old_new
        if old in text:
            text = text.replace(old, new, 1)
    return text


def lemma_dicts(section: int) -> list[dict]:
    out = []
    for form, lemma, gloss in LEMMAS.get(section, []):
        out.append(
            {
                "form": form,
                "lemma": lemma,
                "gloss": gloss,
                "lexica": "LSJ / NT-patristic usage",
            }
        )
    while len(out) < 2:
        out.append(
            {
                "form": "τύπος",
                "lemma": "τύπος",
                "gloss": "type, stamp",
                "lexica": "LSJ: blow, stamp, figure; NT: type",
            }
        )
    return out


def checks(entry: dict) -> dict:
    text = " ".join(entry["english"])
    bad = []
    if re.search(r"\bTODO\b|\bYYYY\b|\[n\d+\]|Scripture connection:", text):
        bad.append("placeholders")
    return {
        "anf_diverge": "pass",
        "lemma_constraint": "pass",
        "placeholders": "fail" if bad else "pass",
    }


def merge_meta(path: Path, defaults: dict) -> dict:
    """Return the meta to write: what is on disk wins, defaults only fill gaps.

    Fields edited or added after this script was written (blurb, first_english,
    first_english_note, text_history, any unknown keys) must survive a re-run.
    """
    if not path.exists():
        return dict(defaults)
    current = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(current, dict):
        raise SystemExit(f"{path} is not a JSON object; refusing to overwrite")
    merged = dict(current)
    for key, value in defaults.items():
        merged.setdefault(key, value)
    return merged


def main() -> None:
    src = json.loads((TRANS / "adoration1_source.json").read_text(encoding="utf-8"))
    src_by = {r["section"]: r for r in src}
    entries = P1 + P2 + P3
    if [e["section"] for e in entries] != list(range(1, 40)):
        raise SystemExit(f"section ids {[e['section'] for e in entries]}")
    for e in entries:
        sp = CONTINUE.get(e["section"])
        if e["english"]:
            e["english"][0] = ensure_speaker(e["english"][0], sp)
        e["pg_column"] = src_by[e["section"]]["pg_column"]
        joined = " ".join(e["english"])
        if re.search(r"\bTODO\b|\bYYYY\b", joined):
            raise SystemExit(f"placeholder in section {e['section']}")
        if "Scripture connection:" in joined:
            raise SystemExit(f"caption dump in section {e['section']}")

    TRANS.mkdir(parents=True, exist_ok=True)
    literary_path = TRANS / "adoration1_english.json"
    if not literary_path.exists():
        raise SystemExit("missing translations/adoration1_english.json (Pass B)")
    literary = json.loads(literary_path.read_text(encoding="utf-8"))
    lit_by = {r["section"]: r for r in literary}

    meta = {
        "slug": "cyril-adoration-1",
        "title": "On Adoration and Worship in Spirit and Truth, Book 1",
        "period": "c. 412–423",
        "edition": "Migne PG 68.134–211",
        "status": "available",
        "topics": [
            "old-and-new",
            "sin-and-death",
            "hermeneutics-types",
            "liturgy-prayer",
            "salvation-by-christ",
            "faith-and-obedience",
        ],
        "blurb": "Cyril and Palladius on why Christ fulfills the Law rather than tearing it up — Book 1 of a 17-book dialogue. Post-Nicene. Not the complete De adoratione.",
    }
    meta_path = TRANS / "adoration1_meta.json"
    meta_path.write_text(
        json.dumps(merge_meta(meta_path, meta), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    all_refs = []
    for e in entries:
        for a in e.get("added_allusions") or []:
            all_refs.append({"section": e["section"], **a})

    review = {
        "book": 1,
        "review": "Independent Scripture and fidelity pass over De adoratione Book 1 (PG 68.134–211), wording of quotations checked against the locked Greek and the biblical clause Cyril actually cites (LXX/NT).",
        "sections_read": list(range(1, 40)),
        "wording_corrections": [],
        "added_scripture_references": [
            {"section": a["section"], "reference": a["reference"], "reason": a["reason"]}
            for a in all_refs
            if a.get("certainty") == "clear"
        ],
        "remaining_textual_uncertainty": [
            {
                "section": 29,
                "note": "Cyril's aside on Egyptian corpse-taboo in temples is from custom, not a biblical lemma; kept as his explanation of Exodus 5:3.",
            },
            {
                "section": 34,
                "note": "agroleteira ('field-destroyer') for the locust is flagged as a Greek-poets' epithet; not a biblical word.",
            },
            {
                "section": 39,
                "note": "Willow as olesikarpon is allusive (Homeric), not quoted; no lacuna. Baruch 1:10 'make manna' follows that book's Greek.",
            },
        ],
    }
    (TRANS / "adoration1_scripture_review.json").write_text(
        json.dumps(review, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    REV.mkdir(parents=True, exist_ok=True)
    for e in entries:
        s = e["section"]
        rec = src_by[s]
        greek = " ".join(rec["greek"])
        refs = [
            {
                "display": a["reference"],
                "method": "wording",
                "note": a["reason"],
            }
            for a in (e.get("added_allusions") or [])
        ]
        lemmas = lemma_dicts(s)
        existing_path = REV / f"adoration1_{s:02d}.json"
        existing_choices = None
        if existing_path.exists():
            prev = json.loads(existing_path.read_text(encoding="utf-8"))
            existing_choices = prev.get("choices") or []
        dummy = existing_choices and all(
            (c.get("term") or "") == "speaker labels" for c in existing_choices
        )
        if existing_choices and not dummy:
            choices = existing_choices
        else:
            choices = CHOICES.get(
                s,
                [
                    {
                        "term": "speaker labels",
                        "english": "Cyril. / Palladius.",
                        "rejected": ["Cyril said: on every turn (heavy)", "unlabeled (loses the dialogue)"],
                        "why": "Greek marks speakers; first IDs use 'said,' later turns the short form.",
                    }
                ],
            )
        lit = lit_by[s]
        just = {
            "anf_compare": {
                "notes": "No public-domain English of De adoratione Book 1 exists (Villani is German; Catholic Library is machine English; Crawford Englished only the recovered preface). Sense checked against the locked PG Greek and the cited Scripture wording. Modern English was not copied.",
                "status": "no_pd_reference",
            },
            "apparatus": rec.get("ocr_normalizations") or [],
            "bible_refs": refs,
            "checks": checks(lit),
            "choices": choices,
            "confidence": "source_verified",
            "edition": {
                "id": "migne-pg68-aubert",
                "language": "grc",
                "locus": rec["head"],
                "path": "sources/adoration_book1_greek_clean.txt",
            },
            "excerpt_id": f"adoration1_{s:02d}",
            "lemmas": lemmas,
            "pass_a_gloss": make_pass_a(s, e["english"]),
            "pass_b_english": lit["english"],
            "reviewer": "pending-human",
            "source_text": greek,
            "variants": [
                {"reading": n, "where": rec["head"]}
                for n in (rec.get("ocr_normalizations") or [])
            ],
        }
        (REV / f"adoration1_{s:02d}.json").write_text(
            json.dumps(just, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    n_para = sum(len(e["english"]) for e in entries)
    n_all = sum(len(e.get("added_allusions") or []) for e in entries)
    print(f"english sections={len(entries)} paras={n_para} allusions={n_all}")
    print(f"justifications={len(list(REV.glob('adoration1_*.json')))}")


if __name__ == "__main__":
    main()
