"""
degree_readings.py — the degree layer of a reading.

Takes a point that already carries its `degrees` profile (from degrees.py)
and returns paragraphs, each labelled with the tradition it comes from. Only
techniques that actually apply are reported as findings: a point that isn't
on a critical degree is not given a critical-degree paragraph about itself.
"""

from .engine import ELEMENT_OF, SIGN_ORDER as SIGNS, content, ordinal, section, the

PHASE_RANGES = {1: "0°–9°59'", 2: "10°–19°59'", 3: "20°–29°59'"}


def degrees_content():
    return content()["degrees"]


def _fill(template, **values):
    return template.format(**values)


def degree_layers(point):
    """
    Returns a list of {key, name, tradition, applies, text} for one point.
    `applies` is False for techniques that were checked but found nothing,
    so the UI can show them as checked rather than silently omitting them.
    """
    profile = point["degrees"]
    techniques = degrees_content()["techniques"]
    signs = content()["signs"]
    name = the(point["name"], capital=True)
    sign = point["sign"]
    degree = profile["whole_degree"]
    layers = []

    # Degree theory: always applicable (every degree maps to a sign).
    theory = profile["degree_theory"]
    t = techniques["degree_theory"]
    theory_sign = theory["sign"]
    if theory["same_as_placement"]:
        detail = _fill(t["same_sign"], sign=sign)
    else:
        detail = _fill(t["different"], name=name, sign=sign, theory_sign=theory_sign,
                       theory_style=signs[theory_sign]["style"])
        if theory["same_element"]:
            detail += " " + _fill(t["same_element"], theory_sign=theory_sign, sign=sign,
                                  element=ELEMENT_OF[sign])
    layers.append({
        "key": "degree_theory", "name": t["name"], "tradition": t["tradition"], "applies": True,
        "text": f"{name} is at {degree}°. In degree theory, {degree}° is linked with "
                f"{theory_sign} ({signs[theory_sign]['one_liner'].split(':')[0].lower()}). " + detail,
    })

    # Critical degrees.
    critical = profile["critical"]
    t = techniques["critical"]
    template = t["on"] if critical["is_critical"] else t["off"]
    layers.append({
        "key": "critical", "name": t["name"], "tradition": t["tradition"],
        "applies": critical["is_critical"],
        "text": _fill(template, name=name, degree=degree, sign=sign, modality=critical["modality"],
                      list=", ".join(f"{d}°" for d in critical["degrees_for_modality"])),
    })

    # Anaretic and initial degrees: reported only when they apply.
    sign_index = SIGNS.index(sign)
    if profile["anaretic"]:
        t = techniques["anaretic"]
        layers.append({"key": "anaretic", "name": t["name"], "tradition": t["tradition"], "applies": True,
                       "text": _fill(t["on"], name=name, sign=sign, next_sign=SIGNS[(sign_index + 1) % 12])})
    if profile["initial"]:
        t = techniques["initial"]
        layers.append({"key": "initial", "name": t["name"], "tradition": t["tradition"], "applies": True,
                       "text": _fill(t["on"], name=name, sign=sign, previous_sign=SIGNS[(sign_index - 1) % 12])})

    # Early / middle / late.
    t = techniques["phase"]
    layers.append({"key": "phase", "name": t["name"], "tradition": t["tradition"], "applies": True,
                   "text": _fill(t[profile["phase"]], name=name, sign=sign, degree=degree)})

    # Decan.
    t = techniques["decan"]
    decan = profile["decan"]
    layers.append({
        "key": "decan", "name": t["name"], "tradition": t["tradition"], "applies": True,
        "text": _fill(t["line"], name=name, ordinal=ordinal(decan["number"]), sign=sign,
                      range=PHASE_RANGES[decan["number"]], triplicity_sign=decan["triplicity_sign"],
                      triplicity_style=signs[decan["triplicity_sign"]]["style"],
                      face_ruler=decan["face_ruler"]),
    })

    # Sabian symbol: the degree is calculated; the image text is not shipped.
    t = techniques["sabian"]
    sabian = profile["sabian"]
    layers.append({"key": "sabian", "name": t["name"], "tradition": t["tradition"], "applies": True,
                   "label": sabian["label"], "symbol": None,
                   "text": _fill(t["missing"], name=name, label=sabian["label"])})
    return layers


def degree_summary(point):
    """One paragraph that pulls the layers together without overriding the placement."""
    profile = point["degrees"]
    together = degrees_content()["together"]
    name = the(point["name"], capital=True)
    reasons = []
    if profile["critical"]["is_critical"]:
        reasons.append("a traditional critical degree")
    if profile["anaretic"]:
        reasons.append("the anaretic 29th degree")
    if profile["initial"]:
        reasons.append("the very first degree of the sign")
    text = (_fill(together["emphasis"], name=name, reasons=" and ".join(reasons)) if reasons
            else _fill(together["quiet"], name=name))
    if not profile["degree_theory"]["same_as_placement"]:
        text += " " + _fill(together["theory_tail"], theory_sign=profile["degree_theory"]["sign"])
    return text


def degree_section(point):
    """The 'exact degree' step of a point reading."""
    if "degrees" not in point:
        return None
    layers = degree_layers(point)
    paragraphs = [f"Exact position: {point['formatted_precise']}."]
    for layer in layers:
        if layer["key"] == "critical" and not layer["applies"]:
            continue  # checked, nothing found: shown in the degree view, not repeated here
        paragraphs.append(f"{layer['name']}: {layer['text']}")
    return section("degree", f"The exact degree: {point['formatted']}", *paragraphs)
