from pydantic import BaseModel

from adrenaline.kernel.choices import SettingValue, Source, auto, locked_names, resolve


class Light(BaseModel):
    time: str


def test_the_engine_proposal_stands_when_nothing_is_locked() -> None:
    preferred = SettingValue[Light](value=Light(time="dusk"), source=Source.MERCHANT)
    chosen = resolve(Light(time="noon"), preferred, note="bright for the product")
    assert chosen.value == Light(time="noon")
    assert chosen.source is Source.AUTO
    assert chosen.note == "bright for the product"


def test_a_locked_value_is_never_replaced() -> None:
    locked = SettingValue[Light](value=Light(time="dusk"), source=Source.MERCHANT, locked=True)
    assert resolve(Light(time="noon"), locked) is locked


def test_nothing_given_means_auto() -> None:
    assert resolve(Light(time="noon"), None) == auto(Light(time="noon"))


def test_locked_names() -> None:
    locked = SettingValue[Light](value=Light(time="dusk"), locked=True)
    assert locked_names({"light": locked, "cast": None, "style": auto(Light(time="x"))}) == [
        "light"
    ]


def test_round_trips_through_json() -> None:
    value = SettingValue[Light](value=Light(time="dusk"), source=Source.REFERENCE, locked=True)
    assert SettingValue[Light].model_validate_json(value.model_dump_json()) == value
