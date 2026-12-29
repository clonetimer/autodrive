"""R engineering planner. Keep the learned release study opt-in and isolated."""

from finish_q23 import FinishMixin
from intent_q23 import WithdrawalPolicy
from navigation_r23 import NavigationMixin
from planner_p23 import CorridorPlanner as LongP
from planner_q23 import ShortPlanner as ShortPlanner
from precaution_r23 import Precaution


class CorridorPlanner(FinishMixin, NavigationMixin, WithdrawalPolicy, Precaution, LongP):
    """Combine queue-aware navigation with conservative prebraking relief."""
