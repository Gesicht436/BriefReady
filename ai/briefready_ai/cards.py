from .schema import Candidate, CardSuggestion

_CHOICES = {
    "modern": (
        "Minimal layout with generous spacing",
        "Bold colour and typography",
        "Dark visual theme",
        "Match an existing brand style",
    ),
    "simple": (
        "Short flow with only essential actions",
        "Plain-language labels and instructions",
        "Few choices on each screen",
    ),
    "user friendly": (
        "Clear navigation and labels",
        "Guided steps for common tasks",
        "Accessible controls and text",
    ),
    "clean": (
        "Minimal layout with generous spacing",
        "Consistent typography and colour",
        "Simple navigation with fewer sections",
    ),
    "asap": (
        "Client to provide a specific date",
        "Within one week, if feasible",
        "Within two to three weeks",
    ),
    "soon": (
        "Client to provide a specific date",
        "Within one week, if feasible",
        "Within two to three weeks",
    ),
}


def _matched_terms(point: Candidate) -> list[str]:
    content = f"{point.text} {point.quote or ''}".casefold()
    return [term for term in _CHOICES if term in content]


def suggest_cards(points: list[Candidate]) -> list[CardSuggestion]:
    suggestions: list[CardSuggestion] = []
    for point in points:
        terms = _matched_terms(point)
        if not terms:
            continue

        term = terms[0]
        question = {
            "modern": "What visual direction should 'modern' mean for this project?",
            "simple": "What should 'simple to use' mean for the people using it?",
            "user friendly": "Which usability improvement matters most?",
            "clean": "Which visual detail should 'clean' refer to?",
            "asap": "What delivery timing should replace 'ASAP'?",
            "soon": "What delivery timing should replace 'soon'?",
        }[term]
        suggestions.append(
            CardSuggestion(
                point_id=point.id,
                question=question,
                options=list(_CHOICES[term]),
            )
        )
    return suggestions
