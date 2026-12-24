"""How this server introduces itself in the MCP handshake.

Claude reads the icon only as an inline PNG or JPEG of 64 to 128 px under 10 KB,
and drops serverInfo past about 16,000 characters, so the PNG is written out
here instead of linked. The drawing it comes from is public/goblins/wavelength.svg
in Geoffe-Ga/creekmasons-auth.
"""

from mcp.types import Icon

WEBSITE_URL = "https://geoffe-gallinger.com/workshop/wavelength-goblin/"
INSTRUCTIONS = (
    "Wavelength Goblin offers the catalog of the Archetypal Wavelength: its "
    "layers, its phases, and the words and self-care strategies written for each "
    "combination. List layers and phases to identify IDs before filtering curriculum "
    "or strategies. It keeps nothing about the person using it. When they have "
    "connected their WavelengthWatch journal, wavelength_list_check_ins reads their "
    "own check-ins from it and wavelength_list_own_strategies the strategies they "
    "added, and with their permission others log, correct and delete check-ins. "
    "Never guess a feeling from their words: let them choose. "
    "wavelength_show_dashboard draws one phase as a card."
)
_PNG = (
    "iVBORw0KGgoAAAANSUhEUgAAAIAAAACACAMAAAD04JH5AAAAwFBMVEXisjAbGBWLvk77+PIgHReQxVEmJB"
    "oRDQrZqy/esDBtmzp7p0U2NypZczVymEFFVSqqhyiVdyatqqNPZDBtWCFniDw7RyVURR1EQzmFaiSGg3zO"
    "y8Q1MxxGOhy5kirFmyxqaGEtKiVxojt5dnDk4txWU02mo521sqpgfjiArUlAPThMSUTv7ed7YyLa2NKOi4"
    "SXlI19sERlYlya1Fahnpf2wTJgTh9hTyDg3dUAAAAAAAAAAAAAAAAAAAAAAAAAAAAgLaExAAAAQHRSTlP/"
    "//////////////////////////////////////////////////////////////////////////8AAAAAAA"
    "AAjVRYWgAAChZJREFUeNrtGwlX40YvDvbYiZ37MIHEgdA9YGEpS3fb///LvtE1h684W6Dvey/zuiGZkSWN"
    "pNHlaa93HudxHudxHudxHv+vYzBo/vX+xOVLgqMy/QHUk2L29Gu3Uzh2u/xpViQfwwNQKDa5CipD5Zvi3V"
    "nQ2PebHZALKwNmt5v9e7KgMRdLRcSrEqDZcKnFkLwXB8kSCRkJuLR5Vn8sk/fa/kwxCUOajNCwgZ96dvYO"
    "ekh6SY7Y+UOtF6txmvb1SNPxanG5NUv6I0/eWg1Jb6p49/rfejTuR6XRH4/WvKzh1PRtORj0Zoxb732RIs"
    "HSgLl0oQzY7CQtgDcbdKO/uK8St0z0F2EnDgZEU8ZSqWWL1hKmr/9bp83kiYV0LbCzNowJ0DT0Y/AhRTO3"
    "U8E5aidPLIwEetosgwJsNmYOEjAv5LjhAQAAjOHqKHlkYcjwKmk80Og7BEDwNx6eHeMbd6KvORgzxl3rgb"
    "YMbJ3DU8PvhqHTjvQ1BylzsKmTqT3Q28TZIZnupurI9+xfhp3pgwwY376yfb0fQ04klPMMMKbVUGI6p82M"
    "TqCvORjRU3lZnMaf2tVBb2lcaEUNcAIQ0/ok+pqDNT1XOgksfqa3xEVWcmBczdJTA+hHs3V/KgP3Ch/cee"
    "JfGiKBNRHapKahxBZ3e2HbCGB0In2rhKnFtd+J9SniTtYKnMzYh8G6dQkkgG3/dAb6W1cEFM15++s0w6+F"
    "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"
    "/zOI/zeLvxPyOHx7CMbc85AAAAAElFTkSuQmCC"
)
ICONS = [
    Icon(src=f"data:image/png;base64,{_PNG}", mimeType="image/png", sizes=["128x128"])
]
