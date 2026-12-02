"""Carry pattern numbers across retrained observation versions.

A *pattern number* is the stable handle the coordination group uses to compare
how a session prototype changes from one observation period to the next.  The
K-modes fit itself only knows positional labels (``S1``, ``S2``, ...), which move
whenever the prototypes are re-sorted, so numbers are reconciled against the
currently handed-off version instead of derived from label order.

Only *holdout cards* are anchors.  A card is the pair ``(session id, five
category values)``; an old and a new pattern may share a card only when the id
and every category value are identical in both runs.  The number of shared cards
is the edge weight of a bipartite graph between old and new patterns.  A valid
pairing is an injective matching on positive-weight edges, so every number kept
under the same value shares at least one card with its previous version.  We
choose the pairing that maximises the total number of shared cards.

When several pairings are optimal, only the pairs present in *every* optimal
pairing are safe to carry over.  Each remaining new pattern is issued a number
that has never been used before, so an ambiguous pairing can never silently
relabel a pattern under an old number.
"""
FIELDS = ("site_class", "period", "duration_band", "audience_band", "turnover_band")


def cards_by_pattern(records, prototypes, anchor_ids=None):
    """Collect cards belonging to every pattern of one run, keyed by pattern label.

    ``records`` are the observation-level rows of a successful run (they carry
    ``id``, the five category fields and ``session_pattern``).  ``prototypes``
    maps ``session_pattern`` to its fitted category values.  When ``anchor_ids``
    is given (the retrained run's holdout card IDs) only those cards are kept;
    ``None`` keeps every card so a later version can match against the full
    previous card → pattern map.
    """
    anchors = None if anchor_ids is None else set(anchor_ids)
    table = {
        label: {"prototype": tuple(values[field] for field in FIELDS), "cards": {}}
        for label, values in prototypes.items()
    }
    for record in records:
        label = record["session_pattern"]
        if label not in table or (anchors is not None and record["id"] not in anchors):
            continue
        table[label]["cards"][record["id"]] = tuple(record[field] for field in FIELDS)
    return table


def _shared(current, incoming):
    """Edge weight and shared-card evidence for every old/new pattern pair."""
    weights = {}
    evidence = {}
    for new_label, new_pattern in incoming.items():
        for old_label, old_pattern in current.items():
            shared = []
            for card_id, content in new_pattern["cards"].items():
                previous = old_pattern["cards"].get(card_id)
                if previous is not None and tuple(previous) == tuple(content):
                    shared.append(card_id)
            shared.sort()
            if shared:
                weights[(old_label, new_label)] = len(shared)
                evidence[(old_label, new_label)] = shared
    return weights, evidence


def _positive_matchings(old_labels, new_labels, weights):
    """Yield every matching built from positive-weight edges (as edge sets)."""
    index = {label: position for position, label in enumerate(old_labels)}

    def walk(position, used):
        if position == len(new_labels):
            yield frozenset()
            return
        new_label = new_labels[position]
        yield from walk(position + 1, used)  # leave this new pattern unmatched
        for old_label in old_labels:
            slot = index[old_label]
            pair = (old_label, new_label)
            if slot in used or pair not in weights:
                continue
            for tail in walk(position + 1, used | {slot}):
                yield frozenset({pair}) | tail

    yield from walk(0, frozenset())


def _optimal_matchings(old_labels, new_labels, weights):
    """All matchings that attain the maximum total shared-card count."""
    best = -1
    found = []
    for edges in _positive_matchings(old_labels, new_labels, weights):
        total = sum(weights[edge] for edge in edges)
        if total > best:
            best, found = total, [edges]
        elif total == best:
            found.append(edges)
    return found


def align(current, incoming, used_numbers):
    """Align a retrained pattern set with the currently handed-off version.

    ``current`` maps ``session_pattern`` to ``{"number", "prototype", "cards"}``;
    ``incoming`` has the same shape but no ``number``.  ``used_numbers`` is every
    number ever issued for this project, so a fresh number is genuinely new and
    retired numbers are never recycled.

    Returns a plan with one assignment per incoming pattern (sorted by label),
    the numbers retired from ``current`` and the full set of numbers in use.
    """
    old_labels = sorted(current)
    new_labels = sorted(incoming)
    weights, evidence = _shared(current, incoming)
    optima = _optimal_matchings(old_labels, new_labels, weights)
    robust = set(optima[0]).intersection(*optima[1:]) if optima else set()
    partner = {new_label: old_label for old_label, new_label in robust}

    issued = {int(number) for number in used_numbers}
    issued.update(int(current[label]["number"]) for label in old_labels)
    next_number = max(issued, default=0) + 1

    assignments = []
    for new_label in new_labels:
        candidates = [
            {"number": int(current[old_label]["number"]), "session_pattern": old_label,
             "shared_card_ids": evidence[(old_label, new_label)]}
            for old_label in old_labels
            if (old_label, new_label) in weights
        ]
        candidates.sort(key=lambda candidate: candidate["number"])
        if new_label in partner:
            old_label = partner[new_label]
            number = int(current[old_label]["number"])
            status = "continued"
            previous_number = number
            previous_session_pattern = old_label
            shared = evidence[(old_label, new_label)]
        else:
            number = next_number
            next_number += 1
            issued.add(number)
            status = "renumbered" if candidates else "new"
            previous_number = None
            previous_session_pattern = None
            shared = []
        assignments.append({
            "session_pattern": new_label,
            "number": number,
            "status": status,
            "previous_number": previous_number,
            "previous_session_pattern": previous_session_pattern,
            "shared_card_ids": shared,
            "shared_card_count": len(shared),
            "candidates": candidates,
            "prototype": list(incoming[new_label]["prototype"]),
        })

    continued = {old_label for old_label, _new_label in robust}
    retired = sorted(
        int(current[old_label]["number"])
        for old_label in old_labels
        if old_label not in continued
    )
    return {
        "assignments": assignments,
        "retired_numbers": retired,
        "used_numbers": sorted(issued),
    }


def snapshot(incoming, assignments):
    """Version state that later retrainings align against."""
    numbers = {item["session_pattern"]: item["number"] for item in assignments}
    return {
        label: {
            "number": int(numbers[label]),
            "prototype": list(pattern["prototype"]),
            "cards": {card_id: list(content) for card_id, content in pattern["cards"].items()},
        }
        for label, pattern in incoming.items()
    }
