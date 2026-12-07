SUBROLES = (
    ("copywriter", "Copywriter"),
    ("influencer_reachout", "Influencer Reachout"),
    ("media_buying", "Media Buying"),
    ("creative_generation", "Creative Generation"),
    ("creative_strategy", "Creative Strategy"),
    ("ad_analyst", "Ad Analyst"),
)

SUBROLE_KEYS = frozenset(key for key, _ in SUBROLES)
UNASSIGNED_SUBROLE = "unassigned"
SHARED_SUBROLE = "all"

SUBROLE_EVALUATION_CONFIG = {
    "copywriter": {
        "evaluator": "copywriting",
        "submission_fields": [
            {"key": "brand", "label": "Brand Name", "type": "text", "required": True},
            {
                "key": "task_type",
                "label": "Copywriting task type",
                "type": "select",
                "required": True,
                "options": [
                    {"value": "meta_ad", "label": "Meta Ad"},
                    {"value": "social_caption", "label": "Social Caption"},
                    {"value": "video_script", "label": "Video Script"},
                    {"value": "product_description", "label": "Product Description"},
                ],
            },
            {"key": "platform", "label": "Platform", "type": "text", "required": True},
            {"key": "target_audience", "label": "Target audience", "type": "text", "required": True},
            {"key": "task_objective", "label": "Task objective", "type": "text", "required": True},
            {"key": "creative_brief", "label": "Creative brief (optional)", "type": "textarea", "required": False},
        ],
    },
}


def subrole_label(key: str) -> str:
    if key == UNASSIGNED_SUBROLE:
        return "Unassigned"
    if key == SHARED_SUBROLE:
        return "All subroles"
    return next((label for candidate, label in SUBROLES if candidate == key), key)
