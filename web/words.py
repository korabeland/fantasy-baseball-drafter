"""Plain names for positions, roster spots and scoring categories."""

from __future__ import annotations

POSITIONS = {
    "C": ("catcher", "catchers"),
    "1B": ("first baseman", "first basemen"),
    "2B": ("second baseman", "second basemen"),
    "3B": ("third baseman", "third basemen"),
    "SS": ("shortstop", "shortstops"),
    "LF": ("left fielder", "left fielders"),
    "CF": ("center fielder", "center fielders"),
    "RF": ("right fielder", "right fielders"),
    "OF": ("outfielder", "outfielders"),
    "DH": ("designated hitter", "designated hitters"),
    "SP": ("starting pitcher", "starting pitchers"),
    "RP": ("relief pitcher", "relief pitchers"),
    "P": ("pitcher", "pitchers"),
}

SPOTS = {
    "C": "catcher",
    "1B": "first base",
    "2B": "second base",
    "3B": "third base",
    "SS": "shortstop",
    "LF": "left field",
    "CF": "center field",
    "RF": "right field",
    "OF": "outfield",
    "SP": "starting pitcher",
    "RP": "relief pitcher",
    "P": "pitcher",
    "IF": "infield",
    "MI": "middle infield",
    "CI": "corner infield",
    "UTIL": "utility",
    "BN": "bench",
}

# Keys are the names used in the settings and projections, not always the league's own.
SHORT_CATEGORIES = {"proj_QS": "QS", "proj_SVH": "SV+H"}

CATEGORIES = {
    "R": "runs",
    "HR": "home runs",
    "RBI": "runs batted in",
    "SB": "steals",
    "AVG": "batting average",
    "H": "hits",
    "TB": "total bases",
    "BB": "walks",
    "XBH": "extra-base hits",
    "NSB": "net steals",
    "K": "strikeouts",
    "W": "wins",
    "L": "losses",
    "SV": "saves",
    "HLD": "holds",
    "IP": "innings",
    "proj_QS": "quality starts",
    "proj_SVH": "saves and holds",
}

THREE_DECIMALS = {"AVG", "OBP", "SLG", "OPS"}


def position(code: str, count: int = 1) -> str:
    singular, plural = POSITIONS.get(code, (code, code))
    return singular if count == 1 else plural


def spot(code: str) -> str:
    return SPOTS.get(code, code)


def category(code: str) -> str:
    return CATEGORIES.get(code, SHORT_CATEGORIES.get(code, code))


def short_category(code: str) -> str:
    return SHORT_CATEGORIES.get(code, code)


def capital(text: str) -> str:
    return text[:1].upper() + text[1:]


def stat(code: str, value: float, ratio: bool) -> str:
    if code in THREE_DECIMALS:
        text = f"{value:.3f}"
        return text[1:] if text.startswith("0.") else text
    return f"{value:.2f}" if ratio else f"{round(value):,}"
