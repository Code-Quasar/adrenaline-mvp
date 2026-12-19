"""Handoffs to start a branch from in tests, without running the branches before it."""

from adrenaline.understand.handoff import Understanding
from adrenaline.understand.market.schemas import MarketProfile, Platform
from adrenaline.understand.product.schemas import Benefit, ProductLook, ProductProfile


def understanding(*platforms: Platform) -> Understanding:
    return Understanding(
        product=ProductProfile(
            name="Pocket Blender",
            category="kitchen",
            one_line="A cordless blender for smoothies on the go.",
            features=["cordless", "USB-C charging", "380 ml jar"],
            benefits=[Benefit(benefit="Fresh smoothies anywhere", from_feature="cordless")],
            price="39 EUR",
            proof_points=[],
            objections=["is it strong enough for ice?"],
            look=ProductLook(
                shape="cylinder", colours=["mint"], materials=["plastic"], distinctive_details=[]
            ),
            unknowns=["battery life"],
        ),
        market=MarketProfile(
            country="FR",
            language="fr-FR",
            currency="EUR",
            platforms=platforms or (Platform.TIKTOK,),
        ),
    )
