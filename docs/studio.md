# Adrenaline Studio

Studio is the merchant's in-house creative studio. It decides what an ad should
say and how, produces complete ready-to-publish ads, and lets the merchant refine
them. Its place in the product is described in [product.md](product.md); the
engineering rules it follows are in [engineering-principles.md](engineering-principles.md).

## What Studio does

**Understands the product and its assets.** From photos, links, store data,
existing footage and the merchant's answers, Studio builds an understanding of
what the product is, what it does, how it is used, what must look exactly right
and which assets are worth reusing. Merchant-supplied images, footage and ads are
first-class inputs, not just references.

**Decides the creative strategy.** Positioning, selling angles, customer
motivations and objections, offer, hooks and format, based on the product,
audience, brand and commercial objective.

**Directs the ad.** Script, presenter, voice and language, setting, visual
direction, scene structure, pacing and localization.

**Produces it.** Each part of the ad is made by the most suitable means: reusing
the merchant's assets, editing images, generating images or audiovisual footage,
speech, music, and deterministic composition of text, graphics and branding into
a finished ad.

**Refines it.** The merchant can change any part of an ad (a hook, a line, a
presenter, a scene, a call to action) and only that part is redone.

**Keeps the creative library.** Every creative, produced or imported, is stored
with a structured description of its parts, lineage and results, so it can be
found, compared, varied and reused.

Studio produces many ad styles (presenter and UGC-style ads, demonstrations,
problem–solution, lifestyle, unboxing, cinematic, explainers, statics, carousels
and ad copy). Styles are composable creative approaches chosen from the product
and objective, not rigid templates.

## Creative principles

- **Think at the level of the advertisement, not the prompt.** An ad is a
  composition of scenes, sound, speech, text and branding, each with a purpose.
  Studio first decides what the ad needs, then how each part is best made.
- **Generate what adds meaningful creative value.** Use generation where it makes
  the ad better or makes something possible; reuse good existing material where
  it serves the ad just as well. Avoid unnecessary generation, but never at the
  expense of quality.
- **Reason from the product.** What must the viewer understand? What must be
  shown rather than told? What must stay visually exact? What may be generated?
  What needs authentic evidence?
- **Product fidelity is non-negotiable.** An ad must not misrepresent the
  product's appearance, scale, branding or function. The riskier a production
  method is for a given product, the more control it needs, or the more it should
  rely on real assets. Ask the merchant for more material only when it would materially improve the ad.
- **Exact information is rendered, not generated.** Subtitles, prices, offers,
  calls to action, logos and on-screen text are composed deterministically.
  Subtitles follow the speech actually produced. Arabic, right-to-left text and
  mixed-language speech are handled correctly.
- **Sound is designed deliberately.** Dialogue, voiceover, music and effects are
  controlled independently and mixed deterministically; music is used when the ad
  needs it.
- **Staged, with meaningful merchant control.** The ad takes shape in steps
  (concept, script, presenter and voice, visual direction, scenes, finished ad),
  so direction can be reviewed and changed before expensive production. Strong
  defaults let merchants skip what they don't care about; nothing they care about
  is taken out of their hands.
- **Change parts, not the whole.** Refinement reproduces only what changed.
- **Validate technically, judge creatively with care.** Objective defects
  (broken media, failed renders, wrong duration or format, corrupted audio,
  missing or mistimed subtitles, verifiable product misrepresentation) are
  caught and repaired automatically. Subjective creative judgements inform the
  merchant and Studio's choices; by default they don't cause automatic rejection
  and regeneration.
- **Responsibility for failure.** Technical failures and Adrenaline's own quality
  rejections are Adrenaline's cost. Creative iteration requested by the merchant
  is a normal part of the product.
- **Quality means commercial quality.** An ad must look credible, but it exists
  to persuade and to sell; realism alone is not the goal.
