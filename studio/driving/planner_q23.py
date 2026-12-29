"""Q research candidate. P remains independently selectable for paired tests."""

from finish_q23 import FinishMixin
from intent_q23 import WithdrawalPolicy
from navigation_q23 import NavigationMixin
from planner_p23 import CorridorPlanner as LongP, ShortPlanner as ShortP
from precaution_q23 import Precaution


class ShortPlanner(FinishMixin, WithdrawalPolicy, ShortP):
    """Close interactions and lane selection on compact roads."""


class CorridorPlanner(FinishMixin, NavigationMixin, WithdrawalPolicy, Precaution, LongP):
    """Use long-range navigation and onset shaping in addition to local checks."""
