import importlib

scout_mod = importlib.import_module("sonfack_sfk.agents.scout")
sortie_mod = importlib.import_module("sonfack_sfk.agents.sortie")
from sonfack_sfk.config import EXIT_TP_PCT, SCOUT_VOLUME_MULT
from sonfack_sfk.research_backtest import ResearchParams, applied


def test_research_params_restore_live_defaults():
    before_scout = scout_mod.SCOUT_VOLUME_MULT
    before_tp = sortie_mod.EXIT_TP_PCT
    with applied(ResearchParams(name="essai", scout_volume_mult=5.0, exit_tp_pct=1.2)):
        assert scout_mod.SCOUT_VOLUME_MULT == 5.0
        assert sortie_mod.EXIT_TP_PCT == 1.2
    assert scout_mod.SCOUT_VOLUME_MULT == before_scout == SCOUT_VOLUME_MULT
    assert sortie_mod.EXIT_TP_PCT == before_tp == EXIT_TP_PCT
    assert SCOUT_VOLUME_MULT == 3.0
    assert EXIT_TP_PCT == 2.7
