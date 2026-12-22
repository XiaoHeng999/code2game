"""Interpretable ordinal estimates, independent of installed providers."""
import re

LEVELS = ("simple", "standard", "complex")


def estimate(asset):
    name = str(asset.get("asset_name", "")).lower().replace("_", " ")
    role = str(asset.get("asset_role", "")).lower()
    prompt = str(asset.get("generation_prompt_en", "")).lower()
    # Keep positive requirements in later clauses, even after a negative prompt.
    design = name + " " + re.sub(
        r"(?:\b(?:no|without|avoid|not)\b|不需要|无需|无须|不要|不能|不可|禁止)"
        r"[^,.;，。；\n]*?(?=[,.;，。；\n]|\bbut\b|但|$)", "", prompt,
    )
    geometry = "standard"
    if re.search(r"\b(box|chest|crate|barrel|cube|sphere|ball|coin|rock|cylinder|cone|plank)\b|箱子|木箱|宝箱|金币|球体|石头|圆柱", design):
        geometry = "simple"
    if "character" in role or re.search(
        r"\b(horse|rider|person|character|humanoid|animal|dragon|creature|monster|warrior|robot|vehicle|"
        r"anatom\w*|articulated|mechanism|rigged|intricate (?:structure|geometry|carving))\b|人物|角色|战马|怪物|载具|精密|关节|骨骼|复杂结构",
        design,
    ):
        geometry = "complex"
    texture = "simple"
    if re.search(r"weathered|rusted|scratches|风化|锈蚀", design):
        texture = "standard"
    if re.search(r"intricate|embroid\w*|filigree|ornate|inscription|刺绣|花纹|铭文|精细纹理", design):
        texture = "complex"
    motion = "simple"
    if re.search(
        r"\b(hinged|movable|rotating|openable|opens|closes|swings|sliding)\b"
        r"|\b(?:can|must|should|to) (?:open|close)\b|铰链|旋转|打开|开启|开合|可移动|可滑动", design,
    ):
        motion = "standard"
    if "animated" in role or re.search(r"\b(rigged|articulated|animated|skeletal)\b|绑定|骨骼|关节", design):
        motion = "complex"
    precision = "complex" if re.search(r"tolerance|millimeter|exact dimensions|毫米|公差", design) else "simple"
    return dict(geometry=geometry, texture=texture, motion=motion, precision=precision)


def asset_level(task, asset, dimensions):
    if "difficulty" in asset:
        return asset["difficulty"], "asset.difficulty"
    axes = ("geometry", "texture") if task == "image" else ("geometry", "motion", "precision")
    level = max((dimensions[key] for key in axes), key=LEVELS.index)
    return level, "highest: " + ", ".join(key for key in axes if dimensions[key] == level)
