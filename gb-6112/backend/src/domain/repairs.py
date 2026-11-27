from collections import defaultdict


class LabelShortage(Exception):
    """No complete set of spare labels can be matched to this volume."""

    def __init__(self, shortages):
        self.shortages = dict(shortages)
        super().__init__(self.shortages)

    def describe(self):
        return "、".join(f"{workshop}缺 {count} 张" for workshop, count in sorted(self.shortages.items()))


def group_tickets(tables, tickets):
    """Group the source volume by workshop and target-collation code.

    Members keep registration order (serial, then id); the first member of
    each group is the ticket whose old code is kept.
    """
    groups = tables.groups()
    by_scope = defaultdict(list)
    for ticket in sorted(tickets, key=lambda item: (item.serial, item.id)):
        by_scope[(ticket.workshop, groups[ticket.id])].append(ticket)
    return by_scope


def reserve_winners(tables, tickets):
    """Write each group's keeper under its original code; fail if the target
    unique key unexpectedly accepts two keepers from one group."""
    by_scope = group_tickets(tables, tickets)
    for members in by_scope.values():
        winner = members[0]
        if not tables.try_target(winner, winner.code):
            raise ValueError("分组结果与目标库唯一约束不一致")
    return by_scope


def plan(tables, tickets, budget):
    """Pre-check a volume: find collisions and the tickets that need new labels.

    The keeper of each group is written under its old code. Every other ticket's
    old code must be rejected by the real target unique key. Aliases are not
    invented here: the handover step assigns pre-printed spare labels and
    verifies the finished volume in one shot.
    """
    by_scope = reserve_winners(tables, tickets)
    collision_count = sum(len(group) > 1 for group in by_scope.values())
    required = len(tickets) - len(by_scope)
    permitted = required <= budget
    rows = []
    for group in by_scope.values():
        winner, *displaced = group
        rows.append((winner, winner.code, "保留"))
        for ticket in displaced:
            if tables.try_target(ticket, ticket.code):
                raise ValueError("目标唯一约束未拒绝预期冲突")
            rows.append((ticket, None, "需配标" if permitted else "待改号预算"))
    if tables.count() != len(by_scope):
        raise ValueError("目标库预检行数和分组结果不一致")
    rows.sort(key=lambda entry: (entry[0].serial, entry[0].id))
    return rows, collision_count, required, len(by_scope)


def assign(tables, tickets, stock):
    """Match pre-printed spare labels to every ticket that needs a new code.

    ``stock`` maps workshop -> labels in registration order. For each displaced
    ticket, in the volume's fixed order, the first still-unused label whose code
    the real target unique key accepts is taken. If any ticket cannot be
    matched, ``LabelShortage`` is raised and nothing is reserved: the caller's
    transaction rolls back so not a single label is occupied.
    """
    tables.source_rows(tickets)
    by_scope = reserve_winners(tables, tickets)

    assigned = []
    used = set()
    shortages = defaultdict(int)
    for group in by_scope.values():
        _, *displaced = group
        for ticket in displaced:
            if tables.try_target(ticket, ticket.code):
                raise ValueError("目标唯一约束未拒绝预期冲突")
            chosen = None
            for label in stock.get(ticket.workshop, []):
                if label["id"] in used:
                    continue
                if tables.try_target(ticket, label["code"]):
                    chosen = label
                    break
            if chosen is None:
                shortages[ticket.workshop] += 1
                continue
            used.add(chosen["id"])
            assigned.append((ticket, chosen["id"], chosen["code"]))
    if shortages:
        raise LabelShortage(shortages)
    if tables.count() != len(tickets):
        raise ValueError("目标库试写行数和配标计划不一致")
    return assigned
