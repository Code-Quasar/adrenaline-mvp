from adrenaline.decide.output.capability import OutputStep
from adrenaline.decide.output.schemas import OutputBrief
from adrenaline.kernel.testing import offline_kernel


def test_output_is_a_step_from_its_brief_to_its_result() -> None:
    step = offline_kernel().get("decide.output", OutputStep)
    assert step.brief_type() is OutputBrief
    assert step.result_type().__name__ == "Output"
