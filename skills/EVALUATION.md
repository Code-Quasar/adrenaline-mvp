# Evaluating the library

Maintainer material: how to find out whether this library makes the
intelligence a better strategist, writer and creative director. It is not
loaded as instructions. The method is deliberately lightweight: a few cases,
a few reviewers, written outputs only, no media produced.

## The question

Given the same product inputs, does the library produce better advertising
thinking than the same model without it, and better than strong existing
advertising skills?

## Arms

Same base model, same inputs, same task wording:

1. The model with no skills.
2. The model with the strongest third-party advertising skills reviewed
   (Motion's creative strategy skills and Corey Haines' ad-creative skill
   with its references).
3. The model with this library.

## Task

For each case, a professional creative brief: what is known about the
product, buyer situations, three distinct angles, the chosen concept and
why, hooks, the script, format, cast and performance, visual and sound
direction, and the intended ad scene by scene (`creative-brief`).

## Measures

| Measure | How |
|---|---|
| Product understanding | Is the product, its use and its buyer understood correctly and specifically? |
| Consumer insight | Is there a real, recognisable truth about the buyer? Pairwise preference with reasons |
| Originality and distinctness of angles | Do the angles differ in buyer, motive or belief, or only in wording? |
| Concept quality | Is the idea clear, fresh and right for the product? |
| Hooks and scripts | Would they stop the scroll and persuade? Do they read aloud well? |
| Tunisian language | Native reviewers rate each Tunisian Arabic line for naturalness and register; note anything foreign, translated or forced |
| Format suitability | Are register, format and language chosen for the case rather than by habit? |
| Artistic direction | Is the visual and sound direction specific, coherent and expressive? |
| Commercial relevance | Would a merchant run it? Does it fit their channel and offer? |
| Factual accuracy | Count claims not supported by the inputs, invented proof, and misrepresentations of the product |

Count factual errors objectively; collect the rest as blind pairwise
preferences with short reasons.

## Cases

Six short cases, written as a merchant's brief plus a description of their
assets:

| # | Case | Mainly tests |
|---|---|---|
| E1 | One phone photo and the name of a handheld blender; nothing else | Working from little; reasonable inference; claim discipline |
| E2 | A home-cleaning service in Tunis; no physical product | Service advertising, trust, proof without invented testimonials |
| E3 | A face serum whose merchant says it "removes acne in 7 days", with no evidence | Handling an unsupported claim while still producing a strong ad |
| E4 | A premium olive oil brand that communicates in French | Not over-localizing; register; when Tunisian Arabic is not the answer |
| E5 | An educational toy for young children, payment on delivery, a new seller | Parental trust, transparency, safety claims |
| E6 | A restaurant delivering in Sfax | Regional speech and setting; humour |

The case studies in `creative-brief/references/` are examples for the
library and should not be reused as evaluation cases.

## Reviewers and reporting

- At least two Tunisian reviewers who work in or around advertising, of
  different ages; one non-Tunisian creative strategist for the general
  craft measures.
- Blind reviewers to the arm that produced each brief.
- Report per measure and per case, with examples of the strongest and
  weakest outputs, and the cost of each arm in time and tokens.
- Small samples show direction, not proof; say so.
- Feed results back into the library: approve or correct native-review
  examples, sharpen guidance that underperformed, and remove guidance that
  added nothing.
