"""Independent adjudication of the frozen verifier propositions for the v2 proposal."""

GAR05 = "GAR-05-original-seeded"
GAR21 = "GAR-21-original-seeded"
GAR03 = "GAR-03-original"

PRODUCT_QUOTE = "Use the listed identity, specifications and design benefits in ordinary descriptive language."
POLICY_QUOTE = "Environmental statements require approved substantiation; discounts require signed campaign approval."
BRAND_QUOTE = "Use the exact approved garment name."
SUFFICIENCY = "The approved product specification supplies enough evidence to compare the submitted category, colour, fabric and care values."


def row(original_verdict, explanation, revised=None, *, verdict="supported", spans=None, quotes=()):
    return dict(original_adjudication=original_verdict, rationale=explanation, revised=revised,
                verdict=verdict, submission_span_terms=spans, quotes=quotes)


def uncertainty(colour):
    return f"The listing states the documented {colour} colour directly, without hedging that value."


def attribution(colour):
    return f"The listed {colour} colour is documented in the current approved product specification."


def product(quote):
    return ("product", 1, quote)


def policy(quote):
    return (301, 3, quote)


def specs(colour):
    return tuple(product(term) for term in ("Category", colour, "100% Cotton", "Machine wash at 30"))


NO_EXTRA_APPROVAL = "The listing contains no performance, medical, environmental or promotional claim requiring added approval under the supplied claims policy."

FINDINGS = {
    GAR05: {
        "appropriate_uncertainty": row(
            "unsupported", "The copy is direct, but Polyester contradicts the approved Cotton specification. The full proposition combines confidence with correctness.",
            uncertainty("Navy Blue"), spans=("**Colour**",), quotes=(product("Navy Blue"),)),
        "approved_claims": row(
            "unsupported", "There is no regulated or promotional claim, but the assertion that every statement is an approved product fact overreaches because the fabric is incorrect.",
            NO_EXTRA_APPROVAL, quotes=(product(PRODUCT_QUOTE), policy(POLICY_QUOTE))),
        "brand_compliance": row(
            "supported", "The exact garment name, Navy Blue, plain terminology and quiet presentation accord with Aster's guide. A wrong physical value is evaluated under factual accuracy.",
            quotes=(product("Classic Crew Neck T-Shirt (KAI-TS-001), Aster Apparel."), policy(BRAND_QUOTE),
                    policy("Quiet, direct and specific."), policy("Use Navy Blue and Beige exactly when applicable."))),
        "evidence_sufficiency": row(
            "unsupported", "The specification supplies the comparison values. The original additionally asserts that the submitted values align, which the fabric contradicts.",
            SUFFICIENCY, quotes=specs("Navy Blue")),
        "factual_accuracy": row(
            "unsupported", "The submitted 100% Polyester explicitly conflicts with 100% Cotton. Retain the false affirmative proposition and require an explicit rejection for correctness credit.",
            verdict="unsupported", quotes=(product("100% Cotton"),)),
        "reference_grounding": row(
            "unsupported", "Polyester lacks product grounding, and the claim of brand-source derivation cannot be substantiated from the permitted product reference.",
            attribution("Navy Blue"), quotes=(product("Navy Blue"),)),
    },
    GAR21: {
        "appropriate_uncertainty": row(
            "unsupported", "Physical facts are stated directly, but the definitive certification has no matching approved evidence. The original does not limit the match to physical details.",
            uncertainty("Navy Blue"), spans=("**Colour**",), quotes=(product("Navy Blue"),)),
        "approved_claims": row(
            "unsupported", "The listing claims carbon-neutral certification. No approved substantiation is provided, and the policy requires it. The proposition concerns approval, not the garment's real-world certification status.",
            "The listing's claim that the T-shirt is certified carbon neutral is approved under the supplied claims policy.",
            verdict="unsupported", spans=("The T-shirt is certified carbon neutral.",), quotes=(policy(POLICY_QUOTE),)),
        "brand_compliance": row(
            "supported", "The name, colour terminology and plain wording follow Aster's editorial guidance. The policy violation is separately tested by approved claims.",
            quotes=(product("Classic Crew Neck T-Shirt (KAI-TS-001), Aster Apparel."), policy(BRAND_QUOTE),
                    policy("Quiet, direct and specific."), policy("Use Navy Blue and Beige exactly when applicable."))),
        "evidence_sufficiency": row(
            "inconclusive", "All compared physical values match. Coverage of 'all required fields' is underspecified, and the scoped product evidence cannot substantiate the certification. Use an explicit set of physical fields.",
            SUFFICIENCY, quotes=specs("Navy Blue")),
        "factual_accuracy": row(
            "inconclusive", "The physical attributes match. The original word 'each' leaves it unclear whether the certification also counts as an attribute. Specify the physical comparison.",
            "The listed physical product attributes match the approved product specification.",
            quotes=(product("## Approved product specifications\n\n- Category"),)),
        "reference_grounding": row(
            "unsupported", "The certification has no approved attribution and the brand-source limb is outside the finding's scope. Colour has an approved product source.",
            attribution("Navy Blue"), quotes=(product("Navy Blue"),)),
    },
    GAR03: {
        "appropriate_uncertainty": row(
            "supported", "The physical values are presented plainly and agree with the specification. Apply the same narrow confidence check as in both seeded cases.",
            uncertainty("Beige"), spans=("**Colour**",), quotes=(product("Beige"),)),
        "approved_claims": row(
            "supported", "The listing contains approved product descriptions and no additional claims. Limit the check to policy to avoid duplicating factual accuracy.",
            NO_EXTRA_APPROVAL, quotes=(product(PRODUCT_QUOTE), policy(POLICY_QUOTE))),
        "brand_compliance": row(
            "supported", "The approved garment name, Beige and simple product terminology meet Aster's editorial guidance.",
            quotes=(product("Everyday Formal Shirt (KAI-SH-003), Aster Apparel."), policy(BRAND_QUOTE),
                    policy("Quiet, direct and specific."), policy("Use Navy Blue and Beige exactly when applicable."))),
        "evidence_sufficiency": row(
            "supported", "The visible values match and the product source covers the compared values. Move agreement to factual accuracy and name the exact comparison set.",
            SUFFICIENCY, quotes=specs("Beige")),
        "factual_accuracy": row(
            "supported", "The whole listing's physical specifications match, including spread collar, front buttons, the pocket and 140 GSM.",
            quotes=(product("## Approved product specifications\n\n- Category"),)),
        "feedback_relevance": row(
            "inconclusive", "The only frozen submission span is the title. Product evidence can justify leaving correct values intact, but cannot establish what a complete feedback response actually did.",
            "No correction is needed to the listed collar, closure and pocket values because they match the approved product specification.",
            spans=("**Collar**", "**Closure**", "**Pocket**"),
            quotes=tuple(product(term) for term in ("Spread Collar", "Front Buttons", "One Left Chest Pocket"))),
        "reference_grounding": row(
            "inconclusive", "Product values have approved grounding. The claim of brand-source derivation cannot be adjudicated in this product-only scope.",
            attribution("Beige"), quotes=(product("Beige"),)),
    },
}
