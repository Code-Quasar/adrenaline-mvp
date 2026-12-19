"""Decide > Environment: the world of the ad, from its three parts."""

from adrenaline.decide.environment.light_and_time.schemas import LightAndTime
from adrenaline.decide.environment.location.schemas import Location
from adrenaline.decide.environment.set_and_props.schemas import SetAndProps
from adrenaline.kernel.contract import FrozenSchema


class Environment(FrozenSchema):
    location: Location
    set_and_props: SetAndProps
    light_and_time: LightAndTime
