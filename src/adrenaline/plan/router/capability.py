"""Plan > Router: which make node and model render each scene, from what the scene is.

Local and free. A render no node can make yet is refused here, before
anything is spent.
"""

from adrenaline.kernel.factory import Kernel
from adrenaline.kernel.step import ComputeStep
from adrenaline.make.image.capability import NANO_BANANA_MODEL_ID
from adrenaline.make.video.capability import OMNI_MODEL_ID
from adrenaline.plan.router.schemas import Route, RouterBrief, Routing
from adrenaline.plan.storyboard.schemas import Render

# What each render is made by today: the node, and its model.
MADE_BY: dict[Render, tuple[str, str]] = {
    Render.CLIP: ("make.video", OMNI_MODEL_ID),
    Render.STILL: ("make.image", NANO_BANANA_MODEL_ID),
}


class UnroutableSceneError(ValueError):
    """No node can make this kind of scene yet."""


class RouterStep(ComputeStep[RouterBrief, Routing]):
    version = "plan.router/1"

    def compute(self, brief: RouterBrief) -> Routing:
        routes: list[Route] = []
        for scene in brief.storyboard.scenes:
            made_by = MADE_BY.get(scene.render)
            if made_by is None:
                raise UnroutableSceneError(
                    f"scene {scene.id}: nothing makes {scene.render.value} scenes yet"
                )
            node, model = made_by
            routes.append(Route(scene=scene.id, node=node, model=model))
        return Routing(routes=tuple(routes))


def build(kernel: Kernel) -> RouterStep:
    return RouterStep()
