from adrenaline.kernel.contract import Area, LayerManifest

MANIFEST = LayerManifest(
    title="Middleware",
    summary=(
        "The chain the kernel runs around every feature call: scope, settings, mode, cost, "
        "approval, ledger, quality and policy. Features never import it."
    ),
    area=Area.MIDDLEWARE,
    rank=7,
)
