"""Les 8 agents SONFACK SFK. Chacun rend seulement OUI/NON avec sa raison."""

from .filtre import evaluate as filtre
from .marche import evaluate as marche
from .maitre import evaluate as maitre
from .risque import evaluate as risque
from .scout import evaluate as scout
from .sniper import evaluate as sniper
from .sortie import evaluate as sortie
from .tendance import evaluate as tendance

__all__ = [
    "scout",
    "filtre",
    "marche",
    "tendance",
    "sniper",
    "risque",
    "sortie",
    "maitre",
]
